from io import BytesIO
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from PIL import Image, ImageOps, UnidentifiedImageError


TAILLE_MAX_OCTETS = 5 * 1024 * 1024
PIXELS_MAX = 25_000_000
DOSSIER_PHOTOS = "profils"


class PhotoProfilInvalide(ValueError):
    """Erreur de validation d'une photo de profil."""


def _dossier_prive():
    racine = Path(settings.STOCKAGE_ROOT).resolve()
    dossier = (racine / DOSSIER_PHOTOS).resolve()

    if dossier.parent != racine:
        raise RuntimeError("Chemin de stockage des profils invalide.")

    dossier.mkdir(parents=True, exist_ok=True)
    return dossier


def enregistrer_photo(fichier):
    """
    Valide et réencode une photo JPEG ou PNG.
    Retourne son chemin relatif dans STOCKAGE_ROOT.
    """

    if fichier is None:
        raise PhotoProfilInvalide("Aucune image n'a été fournie.")

    taille = getattr(fichier, "size", None)

    if taille is None or taille <= 0:
        raise PhotoProfilInvalide("Le fichier est vide ou invalide.")

    if taille > TAILLE_MAX_OCTETS:
        raise PhotoProfilInvalide("La photo ne doit pas dépasser 5 Mo.")

    chemin_cree = None

    try:
        fichier.seek(0)

        # Première ouverture : contrôle du format et de l'intégrité.
        with Image.open(fichier) as image_source:
            format_source = image_source.format

            if format_source not in ("JPEG", "PNG"):
                raise PhotoProfilInvalide(
                    "Seules les images JPEG et PNG sont autorisées."
                )

            largeur, hauteur = image_source.size

            if largeur <= 0 or hauteur <= 0:
                raise PhotoProfilInvalide("Dimensions de l'image invalides.")

            if largeur * hauteur > PIXELS_MAX:
                raise PhotoProfilInvalide(
                    "La résolution de cette image est trop élevée."
                )

            image_source.verify()

        # Deuxième ouverture : chargement et réencodage.
        fichier.seek(0)

        with Image.open(fichier) as image_source:
            image_source.load()

            conserver_alpha = (
                "A" in image_source.getbands()
                or "transparency" in image_source.info
            )

            orientee = ImageOps.exif_transpose(image_source)

            if format_source == "JPEG":
                mode = "RGB"
                extension = ".jpg"
                format_sortie = "JPEG"
            else:
                mode = "RGBA" if conserver_alpha else "RGB"
                extension = ".png"
                format_sortie = "PNG"

            # Nouvelle image sans les métadonnées de la source.
            image_propre = Image.new(mode, orientee.size)
            image_propre.paste(orientee.convert(mode))

            tampon = BytesIO()

            if format_sortie == "JPEG":
                image_propre.save(
                    tampon,
                    format="JPEG",
                    quality=88,
                    optimize=True,
                )
            else:
                image_propre.save(
                    tampon,
                    format="PNG",
                    optimize=True,
                )

            contenu = tampon.getvalue()
            image_propre.close()

            if len(contenu) > TAILLE_MAX_OCTETS:
                raise PhotoProfilInvalide(
                    "La photo réencodée dépasse la limite de 5 Mo."
                )

        dossier = _dossier_prive()
        nom = f"{uuid4().hex}{extension}"
        destination = dossier / nom

        with destination.open("xb") as sortie:
            sortie.write(contenu)

        chemin_cree = destination

        return f"{DOSSIER_PHOTOS}/{nom}"

    except PhotoProfilInvalide:
        raise

    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        ValueError,
    ) as erreur:
        raise PhotoProfilInvalide(
            "L'image est illisible ou endommagée."
        ) from erreur

    finally:
        if chemin_cree is not None and not chemin_cree.exists():
            chemin_cree = None

        try:
            fichier.seek(0)
        except (AttributeError, OSError, ValueError):
            pass


def chemin_photo(chemin_relatif):
    """
    Retourne le chemin absolu d'une photo existante.
    Refuse les chemins qui sortent du dossier privé des profils.
    """

    if not isinstance(chemin_relatif, str):
        return None

    morceaux = chemin_relatif.replace("\\", "/").split("/")

    if len(morceaux) != 2 or morceaux[0] != DOSSIER_PHOTOS:
        return None

    nom = morceaux[1]

    if nom in ("", ".", ".."):
        return None

    if Path(nom).suffix.lower() not in (".jpg", ".png"):
        return None

    racine = Path(settings.STOCKAGE_ROOT).resolve()
    dossier = (racine / DOSSIER_PHOTOS).resolve()
    cible = (dossier / nom).resolve()

    if cible.parent != dossier or not cible.is_file():
        return None

    return cible


def supprimer_photo(chemin_relatif):
    """Supprime uniquement une photo située dans le dossier des profils."""

    cible = chemin_photo(chemin_relatif)

    if cible is not None:
        cible.unlink(missing_ok=True)
