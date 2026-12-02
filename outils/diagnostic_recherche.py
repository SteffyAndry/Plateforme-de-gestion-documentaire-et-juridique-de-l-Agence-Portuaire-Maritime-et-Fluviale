"""Diagnostic de la recherche : temps par terme (base jdoc_charge, serveur deja lance)."""

import argparse
import json
import statistics
import time
import urllib.parse

from mesurer_charge import TERMES, Session


def chronometrer(session, chemin, repetitions=2):
    durees, total = [], "?"
    for _ in range(repetitions):
        debut = time.perf_counter()
        statut, corps = session.get(chemin)
        durees.append(time.perf_counter() - debut)
        if statut == 200:
            try:
                total = json.loads(corps).get("count", "?")
            except Exception:
                total = "?"
        else:
            total = f"HTTP {statut}"
    return statistics.median(durees), total


def main():
    parseur = argparse.ArgumentParser()
    parseur.add_argument("--base", default="http://127.0.0.1:8765")
    parseur.add_argument("--mdp", default="Charge-test-123456")
    args = parseur.parse_args()

    anonyme = Session(args.base)
    interne = Session(args.base)
    interne.connecter("charge_juridique", args.mdp)

    lignes = []
    for terme in TERMES:
        q = urllib.parse.quote(terme)
        d_int, n_int = chronometrer(interne, f"/api/recherche/?q={q}")
        d_pub, n_pub = chronometrer(anonyme, f"/api/public/recherche/?q={q}")
        lignes.append((terme, d_int, n_int, d_pub, n_pub))

    lignes.sort(key=lambda l: l[1], reverse=True)
    print(f"{'Terme':<16}{'Interne (s)':>12}{'Resultats':>11}{'Public (s)':>12}{'Resultats':>11}")
    for terme, d_int, n_int, d_pub, n_pub in lignes[:14]:
        print(f"{terme:<16}{d_int:>12.3f}{str(n_int):>11}{d_pub:>12.3f}{str(n_pub):>11}")
    rares = [l for l in lignes if l[0].startswith("ref")]
    if rares:
        print(
            f"\nTermes rares (ref....) : mediane interne {statistics.median(l[1] for l in rares):.3f} s, "
            f"max {max(l[1] for l in rares):.3f} s"
        )

    print("\nProfondeur de pagination (recherche publique, q=redevance) :")
    for page in (1, 2, 5, 20, 100):
        d, n = chronometrer(anonyme, f"/api/public/recherche/?q=redevance&page={page}", 2)
        print(f"  page {page:<4} {d:.3f} s")


if __name__ == "__main__":
    main()