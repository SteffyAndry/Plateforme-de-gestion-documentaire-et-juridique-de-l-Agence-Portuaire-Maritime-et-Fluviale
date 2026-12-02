"""Extraction du texte natif d'une version (couche de recherche, jamais modifiée dans l'original).

Aucune bibliothèque d'analyse XML n'est utilisée pour les formats Office/OpenDocument : le texte
est extrait par expressions régulières sur des fragments dont la taille est plafonnée, ce qui
écarte les attaques par entités XML et les bombes de décompression.
"""

import html
import re
import zipfile
from pathlib import Path

TEXTE_MAX_CARACTERES = 5_000_000
ENTREE_MAX_OCTETS = 50 * 1024 * 1024
PDF_PAGES_MAX = 3000
SEUIL_TEXTE_PDF = 30  # en dessous, un PDF est considéré comme numérisé (sans couche texte)

EXTENSIONS_IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff", ".webp", ".bmp"}
_OOXML = {
    ".docx": lambda noms: [n for n in noms if n == "word/document.xml"],
    ".xlsx": lambda noms: [n for n in noms if n == "xl/sharedStrings.xml"],
    ".pptx": lambda noms: sorted(
        (n for n in noms if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
        key=lambda n: int(re.findall(r"\d+", n)[0]),
    ),
    ".odt": lambda noms: [n for n in noms if n == "content.xml"],
    ".ods": lambda noms: [n for n in noms if n == "content.xml"],
}
_FIN_PARAGRAPHE = re.compile(r"</(?:w:p|a:p|text:p|text:h|si|row|table:table-row)>")
_BALISES = re.compile(r"<[^>]+>")
_ESPACES = re.compile(r"[ \t\f\v]+")


class ExtractionImpossible(Exception):
    """Le contenu n'a pas pu être lu (fichier chiffré, corrompu, etc.)."""


def _xml_vers_texte(xml):
    xml = _FIN_PARAGRAPHE.sub("\n", xml)
    xml = _BALISES.sub(" ", xml)
    texte = html.unescape(xml)
    lignes = (_ESPACES.sub(" ", ligne).strip() for ligne in texte.split("\n"))
    return "\n".join(ligne for ligne in lignes if ligne)


def _texte_archive(chemin, extension):
    try:
        with zipfile.ZipFile(chemin) as archive:
            noms = [info.filename for info in archive.infolist()]
            morceaux = []
            for nom in _OOXML[extension](noms):
                with archive.open(nom) as flux:
                    brut = flux.read(ENTREE_MAX_OCTETS + 1)
                if len(brut) > ENTREE_MAX_OCTETS:
                    raise ExtractionImpossible("Partie du document trop volumineuse.")
                morceaux.append(_xml_vers_texte(brut.decode("utf-8", errors="replace")))
            return "\n".join(morceaux)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as erreur:
        raise ExtractionImpossible("Archive illisible.") from erreur


def _texte_pdf(chemin):
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        lecteur = PdfReader(str(chemin))
        if lecteur.is_encrypted and not lecteur.decrypt(""):
            raise ExtractionImpossible("PDF protégé par mot de passe.")
        morceaux = []
        total = 0
        for numero, page in enumerate(lecteur.pages):
            if numero >= PDF_PAGES_MAX or total >= TEXTE_MAX_CARACTERES:
                break
            texte = page.extract_text() or ""
            morceaux.append(texte)
            total += len(texte)
        return "\n".join(morceaux)
    except ExtractionImpossible:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, OSError, RecursionError) as erreur:
        raise ExtractionImpossible("PDF illisible.") from erreur


def extraire_texte(chemin, extension):
    """Texte natif du fichier ('' pour une image ou un ancien format binaire)."""
    extension = extension.lower()
    chemin = Path(chemin)
    if extension == ".txt":
        with open(chemin, "rb") as fichier:
            brut = fichier.read(TEXTE_MAX_CARACTERES * 4)
        try:
            texte = brut.decode("utf-8")
        except UnicodeDecodeError:
            texte = brut.decode("cp1252", errors="replace")
    elif extension == ".pdf":
        texte = _texte_pdf(chemin)
    elif extension in _OOXML:
        texte = _texte_archive(chemin, extension)
    else:
        texte = ""
    texte = texte.replace("\x00", "")
    return texte[:TEXTE_MAX_CARACTERES]


def necessite_ocr(extension, texte):
    """Vrai si le fichier n'a pas de couche texte exploitable (image ou PDF numérisé)."""
    extension = extension.lower()
    if extension in EXTENSIONS_IMAGES:
        return True
    return extension == ".pdf" and len(texte.strip()) < SEUIL_TEXTE_PDF
