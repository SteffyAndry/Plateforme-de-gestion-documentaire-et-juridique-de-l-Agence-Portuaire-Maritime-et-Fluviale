"""Filtres structurés lus dans la phrase : type de texte, statut, autorité, domaine, catégorie et année.

Les valeurs possibles viennent des référentiels de la base (aucun code n'est supposé).
"""
import time
from difflib import SequenceMatcher

from django.db.models import Q

from .langage import mots

_MOTS_VIDES = {"de", "du", "des", "la", "le", "les", "d", "l", "et", "en", "au", "aux", "a", "un", "une"}
_DUREE_CACHE = 120  # secondes
_cache = {"instant": 0.0, "groupes": None}

OPERATEURS = {"depuis", "apres", "avant", "entre"}


def racine(jeton):
    """Singulier approximatif : « décrets » -> « decret »."""
    if len(jeton) > 3 and jeton[-1] in "sx":
        return jeton[:-1]
    return jeton


def vider_cache():
    _cache["instant"] = 0.0
    _cache["groupes"] = None


def _referentiels():
    if _cache["groupes"] is not None and time.time() - _cache["instant"] < _DUREE_CACHE:
        return _cache["groupes"]
    from apps.referentiels.models import Autorite, Categorie, Domaine, StatutJuridique, TypeTexte

    groupes = []
    for cle, modele in (
        ("type_texte", TypeTexte),
        ("statut", StatutJuridique),
        ("autorite", Autorite),
        ("domaine", Domaine),
        ("categorie", Categorie),
    ):
        entrees = []
        for objet in modele.objects.filter(actif=True):
            racines = [racine(j) for j in mots(objet.libelle) if j not in _MOTS_VIDES]
            if not racines or set(racines) <= {"autre", "divers"}:
                continue
            if len(racines) == 1 and len(racines[0]) < 4:
                continue
            entrees.append((objet, racines))
        entrees.sort(key=lambda e: -len(e[1]))  # les libellés les plus longs d'abord
        groupes.append((cle, entrees))
    _cache["groupes"] = groupes
    _cache["instant"] = time.time()
    return groupes


def _proche(mot, reference):
    if mot == reference:
        return True
    return (
        len(mot) >= 6
        and len(reference) >= 6
        and mot[0] == reference[0]
        and SequenceMatcher(None, mot, reference).ratio() >= 0.86
    )


def _est_annee(jeton):
    return len(jeton) == 4 and jeton.isdigit() and 1900 <= int(jeton) <= 2100


def _annees(jetons, consommes):
    annee = {}
    eq = []
    n = len(jetons)
    i = 0
    while i < n:
        j = jetons[i]
        suivant = jetons[i + 1] if i + 1 < n else ""
        if j == "entre" and _est_annee(suivant) and i + 2 < n and _est_annee(jetons[i + 2]):
            annee["entre"] = (int(suivant), int(jetons[i + 2]))
            consommes.update({i, i + 1, i + 2})
            i += 3
            continue
        if j in ("depuis", "apres", "avant") and _est_annee(suivant):
            annee[{"depuis": "gte", "apres": "gt", "avant": "lt"}[j]] = int(suivant)
            consommes.update({i, i + 1})
            i += 2
            continue
        if j in OPERATEURS:
            consommes.add(i)  # opérateur sans année : ignoré
        elif _est_annee(j):
            eq.append(int(j))
            consommes.add(i)
        i += 1
    if eq:
        annee["eq"] = eq
    return annee


def extraire(terme):
    """Retourne (filtres, mots_restants, résumé_lisible)."""
    jetons = mots(terme)
    racines = [racine(j) for j in jetons]
    consommes = set()
    filtres = {}

    annee = _annees(jetons, consommes)
    if annee:
        filtres["annee"] = annee

    for cle, entrees in _referentiels():
        for objet, rac in entrees:
            indices = []
            for r in rac:
                for i, m in enumerate(racines):
                    if i not in consommes and i not in indices and _proche(m, r):
                        indices.append(i)
                        break
                else:
                    break
            if len(indices) == len(rac):
                filtres[cle] = objet
                consommes.update(indices)
                break

    restants = [j for i, j in enumerate(jetons) if i not in consommes]
    return filtres, restants, resumer(filtres)


def resumer(filtres):
    lignes = []
    for cle, etiquette in (
        ("type_texte", "type"), ("statut", "statut"), ("autorite", "autorité"),
        ("domaine", "domaine"), ("categorie", "catégorie"),
    ):
        if cle in filtres:
            lignes.append(f"{etiquette} : {filtres[cle].libelle}")
    a = filtres.get("annee") or {}
    if "eq" in a:
        lignes.append("année : " + ", ".join(str(y) for y in a["eq"]))
    if "gte" in a:
        lignes.append(f"depuis {a['gte']}")
    if "gt" in a:
        lignes.append(f"après {a['gt']}")
    if "lt" in a:
        lignes.append(f"avant {a['lt']}")
    if "entre" in a:
        lignes.append(f"entre {a['entre'][0]} et {a['entre'][1]}")
    return lignes


def _q_annee(a):
    """L'année peut être celle du texte juridique ou celle du document (non juridique)."""
    def les_deux(suffixe, valeur):
        return Q(**{f"texte_juridique__annee{suffixe}": valeur}) | Q(**{f"date_document__year{suffixe}": valeur})

    q = Q()
    if "eq" in a:
        q &= les_deux("__in", a["eq"])
    if "gte" in a:
        q &= les_deux("__gte", a["gte"])
    if "gt" in a:
        q &= les_deux("__gt", a["gt"])
    if "lt" in a:
        q &= les_deux("__lt", a["lt"])
    if "entre" in a:
        q &= les_deux("__range", a["entre"])
    return q


def appliquer(qs, filtres):
    if "type_texte" in filtres:
        qs = qs.filter(texte_juridique__type_texte=filtres["type_texte"])
    if "statut" in filtres:
        qs = qs.filter(texte_juridique__statut=filtres["statut"])
    if "autorite" in filtres:
        qs = qs.filter(texte_juridique__autorite=filtres["autorite"])
    if "domaine" in filtres:
        qs = qs.filter(texte_juridique__domaine=filtres["domaine"])
    if "categorie" in filtres:
        qs = qs.filter(categorie=filtres["categorie"])
    if "annee" in filtres:
        qs = qs.filter(_q_annee(filtres["annee"]))
    return qs