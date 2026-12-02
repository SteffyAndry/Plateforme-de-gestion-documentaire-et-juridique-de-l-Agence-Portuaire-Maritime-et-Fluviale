"""Test de l'intégration antivirus (CDC §24, §41) avec un analyseur factice.

Vérifie : la configuration par la variable JDOC_ANTIVIRUS_COMMANDE, le comportement d'une valeur vide,
le refus d'un fichier marqué « infecté » (sans fichier résiduel), et le refus par précaution si
l'analyseur est introuvable. Ce test ne remplace pas un essai avec le vrai antivirus (ClamAV + fichier
EICAR) sur le serveur cible.
Garde-fous : base jdoc_charge et stockage dédié charge/stockage_mesure uniquement.
Usage : python outils/tester_antivirus.py
"""

import sys

MARQUEUR = b"JDOC-TEST-INFECTE"


def analyseur(chemin):
    with open(chemin, "rb") as fichier:
        return 1 if MARQUEUR in fichier.read() else 0


if __name__ == "__main__" and len(sys.argv) > 2 and sys.argv[1] == "--analyseur":
    sys.exit(analyseur(sys.argv[2]))

import os  # noqa: E402
from pathlib import Path  # noqa: E402

racine = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(racine / "backend"))
os.environ["DB_NAME"] = "jdoc_charge"
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings_charge"
os.environ["JDOC_STOCKAGE_ROOT"] = str(racine / "charge" / "stockage_mesure")
os.environ["JDOC_ANTIVIRUS_COMMANDE"] = ",".join(
    [sys.executable.replace("\\", "/"), str(Path(__file__).resolve()).replace("\\", "/"), "--analyseur"]
)

import django  # noqa: E402

django.setup()

import environ  # noqa: E402
from django.conf import settings  # noqa: E402
from django.contrib.auth import get_user_model  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test.utils import override_settings  # noqa: E402

from apps.ged import services  # noqa: E402
from apps.indexation.tests_traitement import pdf_avec_texte  # noqa: E402
from apps.referentiels.models import NiveauConfidentialite, TypeDocument  # noqa: E402

PREFIXE = "[antivirus]"


def nombre_fichiers():
    return sum(1 for p in Path(settings.STOCKAGE_ROOT).rglob("*") if p.is_file())


def main():
    if not str(settings.DATABASES["default"]["NAME"]).startswith("jdoc_charge"):
        sys.exit("Refus : la base n'est pas une base jdoc_charge.")
    if "stockage_mesure" not in str(settings.STOCKAGE_ROOT):
        sys.exit(f"Refus : stockage inattendu ({settings.STOCKAGE_ROOT}).")
    Path(settings.STOCKAGE_ROOT).mkdir(parents=True, exist_ok=True)

    print("0. Lecture du reglage")
    print(f"  Valeur lue depuis l'environnement : {settings.DEPOT_ANTIVIRUS_COMMANDE}")
    os.environ["JDOC_TEST_VIDE"] = ""
    vide = environ.Env().list("JDOC_TEST_VIDE", default=[])
    if vide:
        print(f"  ATTENTION : une valeur vide donne {vide!r} (liste non vide) : tous les depots seraient refuses.")
    else:
        print(f"  Une valeur vide donne {vide!r} : aucune analyse, comportement attendu.")

    agent = get_user_model().objects.get(username="charge_agent")
    type_doc = TypeDocument.objects.filter(actif=True).exclude(code="texte_juridique").first()
    niveau = NiveauConfidentialite.objects.get(code="interne")

    def deposer(titre, contenu):
        return services.deposer_document(
            auteur=agent,
            fichier=SimpleUploadedFile("test.pdf", contenu, content_type="application/pdf"),
            champs={
                "titre": f"{PREFIXE} {titre}",
                "type_document": type_doc,
                "service": agent.service,
                "niveau_confidentialite": niveau,
            },
        )

    reussites = 0

    def verifier(libelle, accepte_attendu, contenu, cadre=None):
        nonlocal reussites
        avant = nombre_fichiers()
        try:
            if cadre:
                with cadre:
                    deposer(libelle, contenu)
            else:
                deposer(libelle, contenu)
            accepte, detail = True, "accepte"
        except Exception as erreur:  # noqa: BLE001
            accepte, detail = False, f"{type(erreur).__name__} : {erreur}"
        apres = nombre_fichiers()
        attendu_fichiers = avant + 1 if accepte_attendu else avant
        bon = accepte == accepte_attendu and apres == attendu_fichiers
        reussites += bon
        print(
            f"  {'REUSSI' if bon else 'ECHEC '} {libelle} -> {detail} ; "
            f"fichiers sur disque : {avant} -> {apres} (attendu {attendu_fichiers})"
        )

    print("\n1. Fichier sain, analyseur configure par l'environnement")
    verifier("fichier sain", True, pdf_avec_texte("Document sain."))
    print("2. Fichier marque infecte")
    verifier("fichier infecte", False, pdf_avec_texte("Document.") + b"\n%JDOC-TEST-INFECTE\n")
    print("3. Analyseur introuvable (refus par precaution)")
    verifier(
        "analyseur introuvable",
        False,
        pdf_avec_texte("Document sain."),
        cadre=override_settings(DEPOT_ANTIVIRUS_COMMANDE=["C:/inexistant/antivirus.exe"]),
    )
    print(f"\nResultat : {reussites}/3")


if __name__ == "__main__":
    main()