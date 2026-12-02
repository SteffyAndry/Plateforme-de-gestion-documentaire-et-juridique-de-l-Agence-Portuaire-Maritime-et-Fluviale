"""OCR des documents numérisés (cahier des charges §16).

Le texte reconnu est une couche de recherche : l'original n'est jamais modifié. Le moteur est
Tesseract, appelé comme programme externe (sans shell), page par page. Les PDF sont rendus en
images avec pypdfium2 ; aucun outil système supplémentaire n'est nécessaire.
"""

import csv
import io
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings

from .extraction import EXTENSIONS_IMAGES

PAGES_MAX_DEFAUT = 300
DPI_DEFAUT = 300
DELAI_PAGE_DEFAUT = 300


class OcrIndisponible(Exception):
    """Tesseract n'est pas installé ou pas configuré sur ce poste."""


class OcrEchec(Exception):
    """Le fichier n'a pas pu être traité par l'OCR (illisible, protégé, trop volumineux...)."""


@dataclass(frozen=True)
class ResultatOcr:
    texte: str
    qualite: float  # confiance moyenne des mots reconnus, de 0 à 100
    pages: int
    moteur: str


def commande():
    return getattr(settings, "OCR_TESSERACT_COMMANDE", "") or "tesseract"


def disponible():
    """Vrai si l'exécutable Tesseract est trouvé."""
    return shutil.which(commande()) is not None


def _langues():
    return getattr(settings, "OCR_LANGUES", "fra") or "fra"


def _options_donnees():
    dossier = getattr(settings, "OCR_TESSDATA_DIR", "")
    return ["--tessdata-dir", str(dossier)] if dossier else []


def _executer(arguments, delai):
    if not disponible():
        raise OcrIndisponible("Tesseract est introuvable (voir OCR_TESSERACT_COMMANDE).")
    try:
        return subprocess.run(
            [commande(), *arguments], capture_output=True, timeout=delai, check=False
        )
    except subprocess.TimeoutExpired as erreur:
        raise OcrEchec("Délai dépassé pendant la reconnaissance d'une page.") from erreur
    except OSError as erreur:
        raise OcrIndisponible(f"Tesseract ne peut pas être lancé : {erreur}") from erreur


def moteur():
    """Nom et version du moteur, enregistrés avec chaque résultat."""
    resultat = _executer(["--version"], 30)
    sortie = (resultat.stdout or resultat.stderr).decode("utf-8", errors="replace")
    premiere = sortie.strip().splitlines()[0].strip() if sortie.strip() else "tesseract"
    return f"{premiere} ({_langues()})"[:100]


def analyser_tsv(tsv):
    """Texte et confiances à partir de la sortie TSV de Tesseract.

    Renvoie (texte, liste des confiances des mots). Les lignes d'un même paragraphe sont
    séparées par un saut de ligne, les paragraphes par une ligne vide.
    """
    lignes = {}
    ordre = []
    confiances = []
    lecteur = csv.reader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    for rangee in lecteur:
        if len(rangee) < 12 or rangee[0] != "5":  # niveau 5 = mot
            continue
        mot = rangee[11].strip()
        if not mot:
            continue
        try:
            confiance = float(rangee[10])
        except ValueError:
            continue
        if confiance < 0:
            continue
        cle = (rangee[2], rangee[3], rangee[4])  # bloc, paragraphe, ligne
        if cle not in lignes:
            lignes[cle] = []
            ordre.append(cle)
        lignes[cle].append(mot)
        confiances.append(confiance)

    morceaux = []
    precedent = None
    for cle in ordre:
        if precedent is not None and cle[:2] != precedent[:2]:
            morceaux.append("")
        morceaux.append(" ".join(lignes[cle]))
        precedent = cle
    return "\n".join(morceaux), confiances


def _reconnaitre_image(chemin_png):
    delai = getattr(settings, "OCR_DELAI_PAGE_SECONDES", DELAI_PAGE_DEFAUT)
    resultat = _executer(
        [
            str(chemin_png),
            "stdout",
            "-l",
            _langues(),
            *_options_donnees(),
            "-c",
            "tessedit_create_tsv=1",
        ],
        delai,
    )
    if resultat.returncode != 0:
        detail = resultat.stderr.decode("utf-8", errors="replace").strip()[:300]
        raise OcrEchec(f"Tesseract a échoué : {detail or 'code ' + str(resultat.returncode)}")
    return analyser_tsv(resultat.stdout.decode("utf-8", errors="replace"))


def _pages_pdf(chemin, dossier):
    import pypdfium2 as pdfium

    maximum = getattr(settings, "OCR_PAGES_MAX", PAGES_MAX_DEFAUT)
    echelle = getattr(settings, "OCR_RESOLUTION_DPI", DPI_DEFAUT) / 72
    try:
        document = pdfium.PdfDocument(str(chemin))
    except (pdfium.PdfiumError, OSError) as erreur:
        raise OcrEchec("PDF illisible ou protégé par mot de passe.") from erreur
    try:
        total = len(document)
        if total > maximum:
            raise OcrEchec(f"Document trop long pour l'OCR ({total} pages, maximum {maximum}).")
        for numero in range(total):
            page = document[numero]
            try:
                image = page.render(scale=echelle).to_pil().convert("L")
            finally:
                page.close()
            destination = dossier / f"page-{numero + 1:05d}.png"
            image.save(destination)
            yield destination
    finally:
        document.close()


def _pages_image(chemin, dossier):
    from PIL import Image, ImageSequence

    maximum = getattr(settings, "OCR_PAGES_MAX", PAGES_MAX_DEFAUT)
    try:
        with Image.open(chemin) as image:
            for numero, cadre in enumerate(ImageSequence.Iterator(image)):
                if numero >= maximum:
                    raise OcrEchec(f"Image avec trop de pages (maximum {maximum}).")
                destination = dossier / f"page-{numero + 1:05d}.png"
                cadre.convert("L").save(destination)
                yield destination
    except (Image.UnidentifiedImageError, Image.DecompressionBombError, OSError) as erreur:
        raise OcrEchec("Image illisible ou trop volumineuse.") from erreur


def reconnaitre_fichier(chemin, extension):
    """OCR d'un PDF ou d'une image. Renvoie un ResultatOcr ou lève OcrEchec / OcrIndisponible."""
    extension = extension.lower()
    if extension == ".pdf":
        produire = _pages_pdf
    elif extension in EXTENSIONS_IMAGES:
        produire = _pages_image
    else:
        raise OcrEchec(f"Format non pris en charge par l'OCR : {extension}")

    nom_moteur = moteur()
    textes = []
    confiances = []
    pages = 0
    with tempfile.TemporaryDirectory() as temporaire:
        for image in produire(Path(chemin), Path(temporaire)):
            texte, confiance = _reconnaitre_image(image)
            textes.append(texte)
            confiances.extend(confiance)
            pages += 1
            image.unlink(missing_ok=True)  # libère l'espace disque page par page
    qualite = sum(confiances) / len(confiances) if confiances else 0.0
    return ResultatOcr(
        texte="\n\n".join(t for t in textes if t),
        qualite=round(qualite, 2),
        pages=pages,
        moteur=nom_moteur,
    )
