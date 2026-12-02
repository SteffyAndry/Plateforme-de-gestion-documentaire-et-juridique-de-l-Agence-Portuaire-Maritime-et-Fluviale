"""Mesure de l'import massif, de l'indexation et du téléchargement (CDC §34, §43).

Garde-fous : base jdoc_charge et stockage dédié charge/stockage_mesure uniquement.
Usage : python outils/mesurer_import.py --documents 200 --tailles 1,10,50
"""

import argparse
import hashlib
import os
import random
import statistics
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
from django.utils import timezone  # noqa: E402

from apps.ged import services  # noqa: E402
from apps.ged.models import Version  # noqa: E402
from apps.indexation import traitement  # noqa: E402
from apps.indexation.models import ContenuIndexe  # noqa: E402
from apps.indexation.tests_traitement import pdf_avec_texte  # noqa: E402
from apps.publication.models import Publication  # noqa: E402
from apps.referentiels.models import NiveauConfidentialite, TypeDocument  # noqa: E402

PREFIXE = "[import]"
MOTS = ["redevance", "surete", "pilotage", "quai", "environnement", "dragage", "balisage", "remorquage"]
LIGNES = []


def ecrire(texte=""):
    print(texte, flush=True)
    LIGNES.append(texte)


def centile(valeurs, p):
    ordonnees = sorted(valeurs)
    return ordonnees[min(len(ordonnees) - 1, int(len(ordonnees) * p / 100))] if ordonnees else 0.0


def texte_ascii(rng, numero):
    phrases = [f"Document d'import numero {numero}."]
    for _ in range(40):
        a, b = rng.choice(MOTS), rng.choice(MOTS)
        phrases.append(f"Les operations de {a} sont soumises aux regles de {b} dans les ports.")
    return " ".join(phrases)


def deposer(auteur, titre, contenu, type_doc, niveau):
    debut = time.perf_counter()
    version = services.deposer_document(
        auteur=auteur,
        fichier=SimpleUploadedFile("mesure.pdf", contenu, content_type="application/pdf"),
        champs={
            "titre": titre,
            "type_document": type_doc,
            "service": auteur.service,
            "niveau_confidentialite": niveau,
        },
    )
    return version, time.perf_counter() - debut


def publier(version, validateur):
    Version.objects.filter(pk=version.pk).update(
        statut="VALIDEE", date_validation=timezone.now(), validateur=validateur
    )
    version.refresh_from_db()
    Publication.objects.create(document=version.document, version=version, publie_par=validateur)
    return version


def telecharger(client, version, repetitions):
    url = f"/api/public/documents/{version.document.public_id}/fichier/"
    mesures = []
    for _ in range(repetitions):
        debut = time.perf_counter()
        reponse = client.get(url)
        empreinte, octets = hashlib.sha256(), 0
        if reponse.status_code == 200:
            morceaux = reponse.streaming_content if getattr(reponse, "streaming", False) else [reponse.content]
            for morceau in morceaux:
                empreinte.update(morceau)
                octets += len(morceau)
        duree = time.perf_counter() - debut
        integre = reponse.status_code == 200 and empreinte.hexdigest() == version.sha256
        mesures.append((reponse.status_code, duree, octets, integre))
    return mesures


def main():
    parseur = argparse.ArgumentParser()
    parseur.add_argument("--documents", type=int, default=200)
    parseur.add_argument("--tailles", default="1,10,50", help="tailles en Mo des fichiers de téléchargement")
    args = parseur.parse_args()

    if not str(settings.DATABASES["default"]["NAME"]).startswith("jdoc_charge"):
        sys.exit("Refus : la base n'est pas une base jdoc_charge.")
    if "stockage_mesure" not in str(settings.STOCKAGE_ROOT):
        sys.exit(f"Refus : stockage inattendu ({settings.STOCKAGE_ROOT}).")
    Path(settings.STOCKAGE_ROOT).mkdir(parents=True, exist_ok=True)

    Utilisateur = get_user_model()
    agent = Utilisateur.objects.get(username="charge_agent")
    resp = Utilisateur.objects.get(username="charge_resp")
    type_doc = TypeDocument.objects.filter(actif=True).exclude(code="texte_juridique").first()
    niveau_interne = NiveauConfidentialite.objects.get(code="interne")
    niveau_public = NiveauConfidentialite.objects.get(code="public")
    ecrire(f"Base : {settings.DATABASES['default']['NAME']} ; stockage : {settings.STOCKAGE_ROOT}")

    # ---- 1. Import massif
    ecrire(f"\n=== 1. Import massif : {args.documents} PDF (un utilisateur, depot par depot) ===")
    latences, echecs = [], 0
    debut = time.perf_counter()
    for i in range(args.documents):
        rng = random.Random(i)
        contenu = pdf_avec_texte(texte_ascii(rng, i))
        try:
            _, duree = deposer(agent, f"{PREFIXE} document {i}", contenu, type_doc, niveau_interne)
            latences.append(duree)
        except Exception as erreur:  # noqa: BLE001
            echecs += 1
            if echecs <= 3:
                ecrire(f"  Echec depot {i} : {type(erreur).__name__} : {erreur}")
    total = time.perf_counter() - debut
    if latences:
        ecrire(
            f"  Deposes : {len(latences)} ; echecs : {echecs} ; duree : {total:.1f} s ; "
            f"debit : {len(latences) / total:.1f} doc/s"
        )
        ecrire(
            f"  Par depot : mediane {statistics.median(latences) * 1000:.0f} ms ; "
            f"p95 {centile(latences, 95) * 1000:.0f} ms ; max {max(latences) * 1000:.0f} ms"
        )
    else:
        ecrire("  Aucun depot reussi : arret.")
        return

    # ---- 2. Indexation
    ecrire("\n=== 2. Indexation (traitement asynchrone de la file d'attente) ===")
    debut = time.perf_counter()
    traitees, tours = 0, 0
    while tours < 2000:
        tours += 1
        nombre = traitement.traiter_en_attente(limite=50)
        traitees += nombre
        if nombre == 0:
            break
    duree = time.perf_counter() - debut
    indexes = ContenuIndexe.objects.filter(version__document__titre__startswith=PREFIXE).count()
    ecrire(f"  Taches traitees : {traitees} en {duree:.1f} s ; documents avec texte indexe : {indexes}/{len(latences)}")
    if traitees and duree > 0:
        ecrire(f"  Debit : {traitees / duree:.1f} tache/s ({duree / traitees * 1000:.0f} ms par tache)")

    # ---- 3. Telechargement
    ecrire("\n=== 3. Telechargement public (fichiers publies, integrite SHA-256 verifiee) ===")
    client = Client(HTTP_HOST="127.0.0.1")
    cas = [("petit PDF", pdf_avec_texte("Petit fichier de mesure du telechargement"), 5)]
    for mo in [int(t) for t in args.tailles.split(",") if t.strip()]:
        base = pdf_avec_texte("Fichier volumineux de mesure du telechargement")
        taille = mo * 1024 * 1024
        cas.append((f"{mo} Mo", base + b"\n%" + b"0" * (taille - len(base) - 2), 3))
    ecrire(f"  {'Fichier':<10}{'HTTP':>6}{'Duree med. (s)':>16}{'Max (s)':>10}{'Debit (Mo/s)':>14}{'Integrite':>11}")
    for libelle, contenu, repetitions in cas:
        try:
            version, _ = deposer(agent, f"{PREFIXE} telechargement {libelle}", contenu, type_doc, niveau_public)
            publier(version, resp)
        except Exception as erreur:  # noqa: BLE001
            ecrire(f"  {libelle:<10} depot impossible : {type(erreur).__name__} : {erreur}")
            continue
        mesures = telecharger(client, version, repetitions)
        durees = [m[1] for m in mesures]
        statuts = sorted({m[0] for m in mesures})
        octets = mesures[0][2]
        debit = (octets / 1024 / 1024) / statistics.median(durees) if octets else 0.0
        integre = "OK" if all(m[3] for m in mesures) else "ECHEC"
        ecrire(
            f"  {libelle:<10}{','.join(map(str, statuts)):>6}{statistics.median(durees):>16.3f}"
            f"{max(durees):>10.3f}{debit:>14.1f}{integre:>11}"
        )

    taille_stockage = sum(p.stat().st_size for p in Path(settings.STOCKAGE_ROOT).rglob("*") if p.is_file())
    ecrire(f"\nStockage de mesure : {taille_stockage / 1024 / 1024:.0f} Mo (dossier {settings.STOCKAGE_ROOT})")

    sortie = racine / "charge" / f"import_{datetime.now():%Y%m%d_%H%M%S}.txt"
    sortie.write_text("\n".join(LIGNES) + "\n", encoding="utf-8")
    print(f"Rapport : {sortie}")


if __name__ == "__main__":
    main()