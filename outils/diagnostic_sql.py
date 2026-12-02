"""Diagnostic SQL de la recherche (base jdoc_charge uniquement, lecture seule)."""

import os
import sys
import time
from pathlib import Path

racine = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(racine / "backend"))
os.environ["DB_NAME"] = "jdoc_charge"
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings_charge"

import django  # noqa: E402

django.setup()

from apps.accounts.policy import documents_publics  # noqa: E402
from apps.ged.models import Document  # noqa: E402
from apps.recherche import services  # noqa: E402


def temps(libelle, fonction, repetitions=2):
    mesures = []
    resultat = None
    for _ in range(repetitions):
        debut = time.perf_counter()
        resultat = fonction()
        mesures.append(time.perf_counter() - debut)
    print(f"  {libelle:<46}{min(mesures):>8.3f} s   ({resultat})")


def cas(nom, base, public):
    print(f"\n=== {nom} ===")
    temps("sans texte : page de 20 (reference)", lambda: len(list(services.rechercher(base(), {}, public)[:20])))
    for terme in ("redevance", "dragage"):
        print(f" -- q={terme}")
        temps("count()", lambda: services.rechercher(base(), {"q": terme}, public).count())
        temps("page 20, tri pertinence", lambda: len(list(services.rechercher(base(), {"q": terme}, public)[:20])))
        temps(
            "page 20, tri date (sans classement)",
            lambda: len(list(services.rechercher(base(), {"q": terme, "tri": "date"}, public)[:20])),
        )

        def avec_extraits():
            docs = list(services.rechercher(base(), {"q": terme}, public)[:20])
            services.extraits(docs, terme, public)
            return len(docs)

        temps("page 20 + extraits", avec_extraits)


cas("PORTAIL PUBLIC", documents_publics, True)
cas("INTERNE (tous documents, sans filtre de droits)", Document.objects.all, False)

print("\n=== EXPLAIN ANALYZE : public, q=redevance, page de 20 ===")
print(services.rechercher(documents_publics(), {"q": "redevance"}, True)[:20].explain(analyze=True, buffers=True))