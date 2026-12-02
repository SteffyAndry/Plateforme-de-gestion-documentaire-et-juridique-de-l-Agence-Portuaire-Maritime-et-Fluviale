"""Mesure de charge de JDoc APMF (CDC §34, §35), bibliothèque standard uniquement.

Usage : python outils/mesurer_charge.py --base http://127.0.0.1:8765 --sortie charge/essai
Chaque scénario est joué à plusieurs niveaux d'utilisateurs simultanés ; le verdict compare le
95e centile à l'objectif du cahier des charges (page courante 2 s, recherche simple 3 s,
recherche avancée 5 s, fiche 3 s). Les erreurs sont ventilées par code HTTP (0 = erreur réseau).
"""

import argparse
import collections
import http.cookiejar
import json
import random
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
TERMES = (
    ["redevance", "sûreté", "pilotage", "quai", "environnement"]
    + ["dragage", "balisage", "remorquage"]
    + [f"ref{n:04d}" for n in range(0, 5000, 97)]
)


class Session:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))

    def get(self, chemin):
        requete = urllib.request.Request(self.base + chemin, headers={"Accept": "application/json"})
        try:
            with self.opener.open(requete, timeout=120) as reponse:
                return reponse.status, reponse.read()
        except urllib.error.HTTPError as erreur:
            return erreur.code, erreur.read()
        except Exception:
            return 0, b""

    def connecter(self, utilisateur, mot_de_passe):
        self.get("/api/auth/csrf/")
        jeton = next(c.value for c in self.cookies if c.name == "csrftoken")
        requete = urllib.request.Request(
            self.base + "/api/auth/login/",
            data=json.dumps({"username": utilisateur, "password": mot_de_passe}).encode(),
            headers={"Content-Type": "application/json", "X-CSRFToken": jeton},
            method="POST",
        )
        with self.opener.open(requete, timeout=60) as reponse:
            if reponse.status != 200:
                raise RuntimeError(f"Connexion refusée ({reponse.status})")


def terme(r):
    return urllib.parse.quote(r.choice(TERMES))


def scenarios(ctx):
    public = [
        ("Accueil : catégories", lambda r: "/api/public/categories/", 2),
        ("Accueil : récents", lambda r: "/api/public/recents/", 2),
        ("Recherche publique simple", lambda r: f"/api/public/recherche/?q={terme(r)}", 3),
        ("Recherche publique, page 5", lambda r: "/api/public/recherche/?q=redevance&page=5", 3),
        ("Fiche publique", lambda r: f"/api/public/documents/{r.choice(ctx['uuid_public'])}/", 3),
    ]
    interne = [
        ("Tableau de bord", lambda r: "/api/interne/tableau-de-bord/", 3),
        ("Qualité du corpus", lambda r: "/api/qualite/", 3),
        ("Liste des documents", lambda r: f"/api/documents/?page={r.randint(1, 30)}", 2),
        ("Recherche interne simple", lambda r: f"/api/recherche/?q={terme(r)}", 3),
        ("Fiche documentaire", lambda r: f"/api/documents/{r.choice(ctx['uuid_interne'])}/", 3),
        ("Documents à traiter", lambda r: "/api/workflow/a-traiter/", 3),
        ("Textes juridiques", lambda r: "/api/juridique/textes/", 3),
    ]
    if ctx["avance"]:
        public.append(
            ("Recherche publique avancée", lambda r: f"/api/public/recherche/?{ctx['avance']}", 5)
        )
        interne.append(
            ("Recherche interne avancée", lambda r: f"/api/recherche/?{ctx['avance']}", 5)
        )
    return public, interne


def centile(valeurs, p):
    if not valeurs:
        return 0.0
    ordonnees = sorted(valeurs)
    return ordonnees[min(len(ordonnees) - 1, int(len(ordonnees) * p / 100))]


def jouer(session, scenario, fils, duree):
    nom, chemin, objectif = scenario
    mesures, verrou = [], threading.Lock()
    for i in range(5):  # échauffement, non compté
        session.get(chemin(random.Random(i)))
    fin = time.perf_counter() + duree

    def boucle(graine):
        r, locales = random.Random(graine), []
        while time.perf_counter() < fin:
            adresse = chemin(r)
            debut = time.perf_counter()
            statut, _ = session.get(adresse)
            locales.append((statut, time.perf_counter() - debut))
        with verrou:
            mesures.extend(locales)

    debut_total = time.perf_counter()
    equipe = [threading.Thread(target=boucle, args=(1000 + i,)) for i in range(fils)]
    for t in equipe:
        t.start()
    for t in equipe:
        t.join()
    ecoule = time.perf_counter() - debut_total
    durees = [d for s, d in mesures if 200 <= s < 400]
    codes = collections.Counter(s for s, _ in mesures if not 200 <= s < 400)
    erreurs = sum(codes.values())
    p95 = centile(durees, 95)
    return {
        "scenario": nom,
        "utilisateurs": fils,
        "requetes": len(mesures),
        "debit": round(len(mesures) / ecoule, 1),
        "mediane": round(centile(durees, 50), 3),
        "p95": round(p95, 3),
        "p99": round(centile(durees, 99), 3),
        "max": round(max(durees), 3) if durees else 0,
        "erreurs": erreurs,
        "codes_erreur": {str(c): n for c, n in sorted(codes.items())},
        "objectif": objectif,
        "verdict": "OK" if durees and p95 <= objectif and erreurs == 0 else "A ANALYSER",
    }


def main():
    parseur = argparse.ArgumentParser()
    parseur.add_argument("--base", default="http://127.0.0.1:8765")
    parseur.add_argument("--duree", type=int, default=15)
    parseur.add_argument("--niveaux", default="1,10,30")
    parseur.add_argument("--sortie", default="charge")
    parseur.add_argument("--avance", default="", help="paramètres de la recherche avancée, ex. annee=2024")
    parseur.add_argument("--mdp", default="Charge-test-123456")
    args = parseur.parse_args()
    niveaux = [int(n) for n in args.niveaux.split(",")]
    sortie = Path(args.sortie)
    sortie.mkdir(parents=True, exist_ok=True)

    anonyme = Session(args.base)
    statut, corps = anonyme.get("/api/public/recents/?taille=50")
    uuid_public = sorted(set(UUID.findall(corps.decode("utf-8", "replace"))))
    if statut != 200 or not uuid_public:
        raise SystemExit(f"Portail public inutilisable (statut {statut}, {len(uuid_public)} documents).")

    interne = Session(args.base)
    interne.connecter("charge_juridique", args.mdp)
    statut, corps = interne.get("/api/documents/?page=1")
    uuid_interne = sorted(set(UUID.findall(corps.decode("utf-8", "replace"))))
    if statut != 200 or not uuid_interne:
        raise SystemExit(f"API interne inutilisable (statut {statut}).")

    ctx = {"uuid_public": uuid_public, "uuid_interne": uuid_interne, "avance": args.avance}
    if args.avance:
        statut_av, corps_av = anonyme.get("/api/public/recherche/?" + args.avance)
        try:
            total_av = json.loads(corps_av).get("count")
        except Exception:
            total_av = "?"
        print(f"Controle recherche avancee : statut HTTP {statut_av}, resultats publics : {total_av}")
    public, interne_sc = scenarios(ctx)
    resultats = []
    print(f"{'Scénario':<30}{'Util.':>6}{'Req.':>8}{'Req/s':>8}{'Méd.':>8}{'p95':>8}{'p99':>8}{'Max':>8}{'Err.':>6}{'Obj.':>6}  Verdict")
    for session, liste in ((anonyme, public), (interne, interne_sc)):
        for nom, chemin, objectif in liste:
            for fils in niveaux:
                ligne = jouer(session, (nom, chemin, objectif), fils, args.duree)
                resultats.append(ligne)
                print(
                    f"{ligne['scenario']:<30}{ligne['utilisateurs']:>6}{ligne['requetes']:>8}{ligne['debit']:>8}"
                    f"{ligne['mediane']:>8}{ligne['p95']:>8}{ligne['p99']:>8}{ligne['max']:>8}"
                    f"{ligne['erreurs']:>6}{ligne['objectif']:>6}  {ligne['verdict']}",
                    flush=True,
                )
    (sortie / "charge_resultats.json").write_text(json.dumps(resultats, indent=2, ensure_ascii=False), encoding="utf-8")
    a_analyser = [r for r in resultats if r["verdict"] != "OK"]
    print(f"\n{len(resultats) - len(a_analyser)}/{len(resultats)} mesures dans l'objectif du CDC.")
    for r in a_analyser:
        print(
            f"  A analyser : {r['scenario']} à {r['utilisateurs']} utilisateur(s) : p95 {r['p95']} s "
            f"(objectif {r['objectif']} s), {r['erreurs']} erreur(s) {r['codes_erreur']}"
        )


if __name__ == "__main__":
    main()
