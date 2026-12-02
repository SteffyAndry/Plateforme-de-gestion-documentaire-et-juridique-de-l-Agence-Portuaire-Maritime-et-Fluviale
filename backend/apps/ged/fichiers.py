"""Réception, contrôle et stockage des fichiers déposés (cahier des charges §24).

Chaque dépôt passe par recevoir() :
  1. extension autorisée ;                   2. type réel du contenu ;
  3. taille maximale ;                       4. analyse antivirus (si configurée) ;
  5. empreinte SHA-256 ;                     6. stockage de l'original sous un nom aléatoire.

Le nom fourni par l'utilisateur n'est jamais utilisé pour construire un chemin.
"""
import hmac
import hashlib
import os
import re
import subprocess
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from django.conf import settings

TAILLE_MAX_DEFAUT = 100 * 1024 * 1024
ZIP_MAX_DEFAUT = 1024 * 1024 * 1024
ZIP_ENTREES_MAX = 5000
ANTIVIRUS_DELAI_SECONDES = 120

MIME_PAR_EXTENSION = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".txt": "text/plain",
}

_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_EXT_OLE = {".doc", ".xls", ".ppt"}
_OOXML = {
    ".docx": "word/document.xml",
    ".xlsx": "xl/workbook.xml",
    ".pptx": "ppt/presentation.xml",
}
_ODF = {
    ".odt": b"application/vnd.oasis.opendocument.text",
    ".ods": b"application/vnd.oasis.opendocument.spreadsheet",
}
_SIGNATURES = {
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".gif": (b"GIF87a", b"GIF89a"),
    ".tif": (b"II*\x00", b"MM\x00*"),
    ".tiff": (b"II*\x00", b"MM\x00*"),
    ".bmp": (b"BM",),
}


class FichierRefuse(Exception):
    """Le fichier déposé est refusé ; le message peut être montré à l'utilisateur."""


@dataclass(frozen=True)
class FichierStocke:
    chemin: str  # relatif à STOCKAGE_ROOT, séparateur "/"
    nom_original: str
    mime: str
    taille: int
    sha256: str
    extension: str


def _racine():
    return Path(settings.STOCKAGE_ROOT).resolve()


def chemin_absolu(relatif):
    """Chemin réel d'un fichier stocké. Refuse tout chemin qui sortirait du stockage."""
    racine = _racine()
    chemin = (racine / relatif).resolve()
    if racine not in chemin.parents:
        raise FichierRefuse("Chemin de stockage invalide.")
    return chemin


def nettoyer_nom(nom):
    """Nom d'affichage : sans dossier, sans caractère de contrôle, 255 caractères au plus."""
    nom = unicodedata.normalize("NFC", str(nom or ""))
    nom = nom.replace("\\", "/").split("/")[-1]
    nom = re.sub(r"[\x00-\x1f\x7f]", "", nom).strip().strip(".")
    if not nom:
        raise FichierRefuse("Nom de fichier manquant.")
    if len(nom) > 255:
        extension = Path(nom).suffix
        nom = nom[: 255 - len(extension)] + extension
    return nom


def _texte_valide(tete):
    # Seuls \t \n \f \r et les octets >= 32 sont admis : pas de NUL ni d'autre contrôle.
    interdits = bytes([9, 10, 12, 13]) + bytes(range(32, 256))
    return not tete.translate(None, interdits)


def _zip_valide(chemin, entree=None, mimetype=None):
    maximum = getattr(settings, "DEPOT_ZIP_MAX_OCTETS", ZIP_MAX_DEFAUT)
    try:
        with zipfile.ZipFile(chemin) as archive:
            infos = archive.infolist()
            if len(infos) > ZIP_ENTREES_MAX:
                raise FichierRefuse("Archive refusée : trop d'éléments.")
            if sum(info.file_size for info in infos) > maximum:
                raise FichierRefuse("Archive refusée : contenu décompressé trop volumineux.")
            if entree is not None:
                return entree in {info.filename for info in infos}
            try:
                info = archive.getinfo("mimetype")
            except KeyError:
                return False
            if info.file_size > 200:
                return False
            with archive.open(info) as flux:
                return flux.read(201).strip() == mimetype
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
        return False


def _controler_contenu(chemin, extension):
    with open(chemin, "rb") as fichier:
        tete = fichier.read(8192)
    if extension == ".txt":
        valide = _texte_valide(tete)
    elif extension == ".pdf":
        valide = b"%PDF-" in tete[:1024]
    elif extension in _EXT_OLE:
        valide = tete.startswith(_OLE)
    elif extension in _OOXML:
        valide = _zip_valide(chemin, entree=_OOXML[extension])
    elif extension in _ODF:
        valide = _zip_valide(chemin, mimetype=_ODF[extension])
    elif extension == ".webp":
        valide = tete[:4] == b"RIFF" and tete[8:12] == b"WEBP"
    elif extension in _SIGNATURES:
        valide = tete.startswith(_SIGNATURES[extension])
    else:
        valide = False
    if not valide:
        raise FichierRefuse("Le contenu du fichier ne correspond pas à son extension.")


def _analyser(chemin):
    commande = list(getattr(settings, "DEPOT_ANTIVIRUS_COMMANDE", []))
    if not commande:
        return
    try:
        resultat = subprocess.run(
            commande + [str(chemin)],
            capture_output=True,
            timeout=ANTIVIRUS_DELAI_SECONDES,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as erreur:
        raise FichierRefuse(
            "Analyse antivirus indisponible : fichier refusé par précaution."
        ) from erreur
    if resultat.returncode == 1:
        raise FichierRefuse("Fichier infecté ou suspect : dépôt refusé.")
    if resultat.returncode != 0:
        raise FichierRefuse("Analyse antivirus en erreur : fichier refusé par précaution.")


def recevoir(fichier):
    """Contrôle et stocke un fichier téléversé (objet Django UploadedFile).

    Renvoie un FichierStocke, ou lève FichierRefuse. Aucun fichier ne reste sur le disque
    en cas de refus.
    """
    nom = nettoyer_nom(getattr(fichier, "name", ""))
    extension = Path(nom).suffix.lower()
    autorisees = {e.lower() for e in getattr(settings, "DEPOT_EXTENSIONS", MIME_PAR_EXTENSION)}
    if extension not in autorisees or extension not in MIME_PAR_EXTENSION:
        raise FichierRefuse(f"Extension non autorisée : {extension or '(aucune)'}.")

    maximum = getattr(settings, "DEPOT_TAILLE_MAX_OCTETS", TAILLE_MAX_DEFAUT)
    dossier_tmp = _racine() / "_tmp"
    dossier_tmp.mkdir(parents=True, exist_ok=True)
    temporaire = dossier_tmp / f"{uuid.uuid4().hex}.part"
    empreinte = hashlib.sha256()
    taille = 0
    try:
        with open(temporaire, "wb") as sortie:
            for bloc in fichier.chunks():
                taille += len(bloc)
                if taille > maximum:
                    raise FichierRefuse(
                        f"Fichier trop volumineux (maximum {maximum // (1024 * 1024)} Mo)."
                    )
                empreinte.update(bloc)
                sortie.write(bloc)
        if taille == 0:
            raise FichierRefuse("Le fichier est vide.")
        _controler_contenu(temporaire, extension)
        _analyser(temporaire)

        maintenant = datetime.now()
        relatif = f"{maintenant:%Y}/{maintenant:%m}/{uuid.uuid4().hex}{extension}"
        destination = chemin_absolu(relatif)
        destination.parent.mkdir(parents=True, exist_ok=True)
        os.replace(temporaire, destination)
    except BaseException:
        temporaire.unlink(missing_ok=True)
        raise

    return FichierStocke(
        chemin=relatif,
        nom_original=nom,
        mime=MIME_PAR_EXTENSION[extension],
        taille=taille,
        sha256=empreinte.hexdigest(),
        extension=extension,
    )


def supprimer(relatif):
    """Supprime un fichier stocké (nettoyage après échec uniquement, jamais une version validée)."""
    chemin_absolu(relatif).unlink(missing_ok=True)


def empreinte_conforme(relatif, attendu):
    """Vrai si le fichier stocké existe et si son SHA-256 est celui enregistré (intégrité, §25)."""
    try:
        chemin = chemin_absolu(relatif)
        empreinte = hashlib.sha256()
        with open(chemin, "rb") as fichier:
            for bloc in iter(lambda: fichier.read(1024 * 1024), b""):
                empreinte.update(bloc)
    except (OSError, FichierRefuse):
        return False
    return empreinte.hexdigest() == attendu

def supprimer_apres_purge(relatif, empreinte_attendue):
    """
    Supprime physiquement un fichier dans le cadre d'une purge définitive.

    Conditions :
    - chemin obligatoirement contenu dans STOCKAGE_ROOT ;
    - empreinte SHA-256 obligatoire ;
    - fichier supprimé uniquement si son empreinte correspond.

    Renvoie False si le fichier est déjà absent.
    Lève FichierRefuse si une vérification échoue.
    """
    if not empreinte_attendue or not re.fullmatch(
        r"[0-9a-fA-F]{64}", str(empreinte_attendue)
    ):
        raise FichierRefuse("Empreinte SHA-256 absente ou invalide.")

    chemin = chemin_absolu(relatif)

    # Suppression idempotente : un précédent essai a pu réussir
    # avant une interruption de la mise à jour de la file.
    if not chemin.exists():
        return False

    if not chemin.is_file():
        raise FichierRefuse("Le chemin de purge ne désigne pas un fichier ordinaire.")

    empreinte = hashlib.sha256()

    with open(chemin, "rb") as fichier:
        for bloc in iter(lambda: fichier.read(1024 * 1024), b""):
            empreinte.update(bloc)

    calculee = empreinte.hexdigest()

    if not hmac.compare_digest(
        calculee.lower(), str(empreinte_attendue).lower()
    ):
        raise FichierRefuse(
            "Empreinte SHA-256 différente : fichier conservé par sécurité."
        )

    chemin.unlink()
    return True