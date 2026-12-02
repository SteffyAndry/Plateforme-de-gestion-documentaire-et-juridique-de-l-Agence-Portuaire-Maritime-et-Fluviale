"""Test de bout en bout de l'OCR (CDC §16, §34) sur des PDF numérisés fabriqués (image seule).

Garde-fous : base jdoc_charge et stockage dédié charge/stockage_mesure uniquement.
Usage : python outils/tester_ocr.py
"""

import io
import os
import sys
import time
from datetime import datetime
from pathlib import Path

racine = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(racine / "backend"))
os.environ["DB_NAME"] = "jdoc_charge"
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings_charge"
os.environ["JDOC_STOCKAGE_ROOT"] = str(racine / "charge" / "stockage_mesure")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.contrib.auth import get_user_model  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import Client  # noqa: E402

from apps.ged import services  # noqa: E402
from apps.indexation import ocr, traitement  # noqa: E402
from apps.indexation.models import ContenuIndexe  # noqa: E402
from apps.referentiels.models import NiveauConfidentialite, TypeDocument  # noqa: E402

PREFIXE = "[ocr]"
MOTS_ATTENDUS = ("redevance", "hydrographique")
MODELE = [
    "La redevance portuaire est due par tout navire.",
    "Le service hydrographique publie les cartes marines.",
    "Le balisage des chenaux est assure par l'Agence.",
    "Les operations de dragage sont soumises a autorisation.",
    "Le present arrete sera publie au journal officiel.",
]
LIGNES = []


def ecrire(texte=""):
    print(texte, flush=True)
    LIGNES.append(texte)


def police():
    from PIL import ImageFont

    for chemin in ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/calibri.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(chemin, 38)
        except OSError:
            continue
    ecrire("  Attention : aucune police TrueType trouvee, police par defaut (OCR degrade).")
    return ImageFont.load_default()


def pdf_numerise(reference, pages):
    """PDF composé uniquement d'images (aucun texte natif), comme un document scanné."""
    from PIL import Image, ImageDraw

    fonte = police()
    images = []
    for page in range(1, pages + 1):
        image = Image.new("RGB", (1654, 2339), "white")  # A4 à 200 dpi
        dessin = ImageDraw.Draw(image)
        dessin.text((120, 100), f"Reference interne {reference} - page {page}", fill="black", font=fonte)
        y = 220
        for n in range(1, 29):
            dessin.text((120, y), f"Article {n} : {MODELE[n % len(MODELE)]}", fill="black", font=fonte)
            y += 65
        images.append(image)
    tampon = io.BytesIO()
    images[0].save(tampon, "PDF", resolution=200.0, save_all=True, append_images=images[1:])
    return tampon.getvalue()


def texte_indexe(version):
    contenu = ContenuIndexe.objects.filter(version=version).first()
    if contenu is None:
        return None, {}
    longueurs = {}
    for champ in ContenuIndexe._meta.get_fields():
        if getattr(champ, "concrete", False) and champ.get_internal_type() == "TextField":
            longueurs[champ.name] = len(getattr(contenu, champ.name, "") or "")
    blob = " ".join(getattr(contenu, nom, "") or "" for nom in longueurs).lower()
    return blob, longueurs


def main():
    try:
        import PIL  # noqa: F401
    except ImportError:
        sys.exit("Pillow est absent : lancer 'pip install pillow' dans le venv, puis relancer.")

    if not str(settings.DATABASES["default"]["NAME"]).startswith("jdoc_charge"):
        sys.exit("Refus : la base n'est pas une base jdoc_charge.")
    if "stockage_mesure" not in str(settings.STOCKAGE_ROOT):
        sys.exit(f"Refus : stockage inattendu ({settings.STOCKAGE_ROOT}).")
    Path(settings.STOCKAGE_ROOT).mkdir(parents=True, exist_ok=True)

    ecrire("=== 0. Disponibilite de l'OCR ===")
    exe = os.environ.get("JDOC_TESSERACT", "")
    donnees = os.environ.get("JDOC_TESSDATA_DIR", "")
    ecrire(f"  Executable : {exe or '(non defini)'} -> {'present' if exe and Path(exe).exists() else 'ABSENT'}")
    fra = Path(donnees) / "fra.traineddata" if donnees else None
    ecrire(f"  Donnees fra : {fra or '(non defini)'} -> {'presentes' if fra and fra.exists() else 'ABSENTES'}")
    disponible = ocr.disponible()
    ecrire(f"  ocr.disponible() : {disponible}")
    if not disponible:
        ecrire("  OCR indisponible : les taches OCR resteraient en attente. Arret du test.")
        return

    Utilisateur = get_user_model()
    agent = Utilisateur.objects.get(username="charge_agent")
    juridique = Utilisateur.objects.get(username="charge_juridique")
    type_doc = TypeDocument.objects.filter(actif=True).exclude(code="texte_juridique").first()
    niveau = NiveauConfidentialite.objects.get(code="interne")

    ecrire("\n=== 1. Depot de PDF numerises (images seules) ===")
    plan = [("scan A", 1), ("scan B", 1), ("scan C", 1), ("scan 5 pages", 5)]
    versions, pages_total = [], 0
    for numero, (libelle, pages) in enumerate(plan, start=1):
        contenu = pdf_numerise(f"OCR-{datetime.now():%H%M%S}-{numero}", pages)
        version = services.deposer_document(
            auteur=agent,
            fichier=SimpleUploadedFile("scan.pdf", contenu, content_type="application/pdf"),
            champs={
                "titre": f"{PREFIXE} {libelle}",
                "type_document": type_doc,
                "service": agent.service,
                "niveau_confidentialite": niveau,
            },
        )
        versions.append(version)
        pages_total += pages
        ecrire(f"  {libelle:<14} {pages} page(s), {len(contenu) / 1024:.0f} Ko")

    ecrire("\n=== 2. Traitement (extraction native -> OCR -> indexation) ===")
    duree_ocr, taches_ocr = 0.0, 0
    for tour in range(1, 7):
        debut = time.perf_counter()
        indexees = traitement.traiter_en_attente(limite=50)
        t_index = time.perf_counter() - debut
        debut = time.perf_counter()
        ocr_n = traitement.traiter_ocr_en_attente(limite=50)
        t_ocr = time.perf_counter() - debut
        duree_ocr += t_ocr
        taches_ocr += ocr_n
        ecrire(f"  tour {tour} : indexation {indexees} tache(s) en {t_index:.1f} s ; OCR {ocr_n} tache(s) en {t_ocr:.1f} s")
        if indexees == 0 and ocr_n == 0:
            break
    if taches_ocr:
        ecrire(f"  OCR : {taches_ocr} tache(s), {duree_ocr:.1f} s au total, soit {duree_ocr / pages_total:.1f} s par page")

    ecrire("\n=== 3. Texte obtenu ===")
    ok = 0
    for (libelle, pages), version in zip(plan, versions):
        blob, longueurs = texte_indexe(version)
        if blob is None:
            ecrire(f"  {libelle:<14} AUCUN contenu indexe")
            continue
        trouves = [m for m in MOTS_ATTENDUS if m in blob]
        ecrire(f"  {libelle:<14} champs texte {longueurs} ; mots retrouves : {trouves}")
        if len(trouves) == len(MOTS_ATTENDUS):
            ok += 1
    ecrire(f"  Documents dont le texte contient tous les mots attendus : {ok}/{len(versions)}")

    ecrire("\n=== 4. Recherche interne sur un mot present seulement dans le texte OCR ===")
    client = Client(HTTP_HOST="127.0.0.1")
    client.force_login(juridique)
    reponse = client.get("/api/recherche/", {"q": "hydrographique", "taille": 50})
    if reponse.status_code == 200:
        donnees_json = reponse.json()
        titres = [r["titre"] for r in donnees_json.get("results", [])]
        nos_titres = [t for t in titres if t.startswith(PREFIXE)]
        ecrire(f"  HTTP 200 ; resultats : {donnees_json.get('count')} ; dont documents OCR : {len(nos_titres)}/{len(versions)}")
    else:
        ecrire(f"  HTTP {reponse.status_code}")

    ecrire("\n=== 5. Etat brut des taches de traitement (diagnostic) ===")
    try:
        from apps.indexation.models import TraitementFichier

        for ligne in list(TraitementFichier.objects.filter(version__in=versions).values())[:8]:
            ecrire(f"  {ligne}")
    except Exception as erreur:  # noqa: BLE001
        ecrire(f"  Lecture impossible : {type(erreur).__name__} : {erreur}")

    sortie = racine / "charge" / f"ocr_{datetime.now():%Y%m%d_%H%M%S}.txt"
    sortie.write_text("\n".join(LIGNES) + "\n", encoding="utf-8")
    print(f"\nRapport : {sortie}")


if __name__ == "__main__":
    main()