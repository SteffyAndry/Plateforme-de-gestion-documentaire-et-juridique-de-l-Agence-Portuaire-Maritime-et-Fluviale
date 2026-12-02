"""Compréhension simple du français, sans modèle externe : normalisation, correction de fautes et intentions."""
import re
import unicodedata
from difflib import get_close_matches

from . import comprehension


def normaliser(texte):
    texte = str(texte or "")
    for ancien, nouveau in (("’", " "), ("'", " "), ("°", " "), ("º", " "), ("œ", "oe"), ("Œ", "oe")):
        texte = texte.replace(ancien, nouveau)
    texte = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode("ascii")
    return texte.lower()


def mots(texte):
    return re.findall(r"\d+(?:[-/]\d+)+|[a-z0-9]+", normaliser(texte))


ORDINAUX = {
    "premier": 1, "premiere": 1, "1er": 1, "1ere": 1,
    "deuxieme": 2, "second": 2, "seconde": 2, "2eme": 2, "2e": 2,
    "troisieme": 3, "3eme": 3, "3e": 3,
    "quatrieme": 4, "4eme": 4, "4e": 4,
    "cinquieme": 5, "5eme": 5, "5e": 5,
    "sixieme": 6, "6eme": 6, "6e": 6,
    "septieme": 7, "7eme": 7, "7e": 7,
    "huitieme": 8, "8eme": 8, "8e": 8,
    "neuvieme": 9, "9eme": 9, "9e": 9,
    "dixieme": 10, "10eme": 10, "10e": 10,
    "dernier": -1, "derniere": -1,
}
MOTS_ETAPES = {
    "brouillon": "BROUILLON", "brouillons": "BROUILLON",
    "preparation": "PREPARATION",
    "verification": "VERIFICATION",
    "validation": "VALIDATION",
    "correction": "RETOUR_CORRECTION",
    "suspendu": "SUSPENDU", "suspendus": "SUSPENDU", "suspendue": "SUSPENDU", "suspendues": "SUSPENDU",
    "retire": "RETIRE", "retires": "RETIRE", "retiree": "RETIRE", "retirees": "RETIRE",
}

STOP = {
    "le", "la", "les", "l", "un", "une", "des", "du", "de", "d", "et", "ou", "a", "au", "aux", "en",
    "dans", "sur", "pour", "par", "avec", "ce", "cet", "cette", "ces", "mon", "ma", "mes", "ton", "ta",
    "tes", "qui", "que", "quoi", "est", "sont", "je", "tu", "il", "elle", "on", "nous", "vous", "moi",
    "me", "te", "se", "s", "y", "n", "no", "numero", "num", "svp", "stp", "plait", "merci", "peux",
    "peut", "pouvez", "veux", "voudrais", "souhaite", "besoin", "donne", "donner", "donnez", "montre",
    "montrer", "montrez", "affiche", "afficher", "affichez", "liste", "lister", "listes", "listez",
    "voir", "consulter", "consulte", "quels", "quelles", "quel", "quelle", "cherche", "chercher",
    "recherche", "rechercher", "trouve", "trouver", "informations", "information", "infos", "info",
    "fiche", "fiches", "detail", "details", "concernant", "propos", "sujet", "document", "documents",
    "texte", "textes", "format", "version", "fichier", "sous", "forme", "aussi", "ainsi", "comment",
    "faut", "dois", "doit", "ca", "c", "ci", "combien", "nombre", "existe", "existent", "avons",
    "avez", "ai", "tous", "toutes", "tout", "ensemble", "ceux", "celui", "celle", "celles", "eux",
    "ils", "elles", "faire", "cela", "non", "qu",
    "derniers", "dernieres", "recent", "recents", "recente", "recentes",
    "explique", "expliquer", "expliquez", "puis", "pouvons", "peuvent",
    # mots qui introduisent un filtre (l'objet du filtre est reconnu à part)
    "domaine", "autorite", "autorites", "type", "types", "statut", "statuts", "annee", "annees",
    "service", "emis", "emise", "pris", "prise", "fonctionne", "fonctionnent",
    # suites de conversation
    "plus", "suite", "suivant", "suivants", "encore", "alors", "ensuite", "pareil", "idem", "egalement",
}
MOTS_EXPORT = {
    "exporter", "exporte", "exportez", "export", "exportation", "telecharger", "telecharge",
    "telechargez", "generer", "genere", "generez", "word", "docx", "pdf", "imprimer",
}
MOTS_CIRCUIT = {
    "circuit", "validation", "valider", "valide", "verification", "deposer", "depose", "deposes",
    "depot", "etape", "etapes", "workflow", "publier", "soumettre", "transmettre", "correction",
    "corriger", "traiter", "tache", "taches", "attente", "etat", "avancement", "progression",
}
MOTS_ACCUEIL = {"bonjour", "salut", "hello", "bonsoir", "coucou", "aide", "help", "menu"}
MOTS_VIGUEUR = {"vigueur", "applicable", "applicables"}
MOTS_PUBLIES = {"publie", "publies", "publiee", "publiees"}
MOTS_CATEGORIES = {"categorie", "categories"}
MOTS_JURIDIQUES = {"juridique", "juridiques"}
MOTS_NON_JURIDIQUES = {"administratif", "administratifs", "administrative", "administratives", "ged", "standard"}
MOTS_TOUS = {"document", "documents"}

VOCABULAIRE = (
    STOP | MOTS_EXPORT | MOTS_CIRCUIT | MOTS_ACCUEIL | MOTS_VIGUEUR | MOTS_PUBLIES
    | MOTS_CATEGORIES | MOTS_JURIDIQUES | MOTS_NON_JURIDIQUES | MOTS_TOUS | set(ORDINAUX)
)
PHRASES_CIRCUIT = re.compile(
    r"\b(a traiter|que dois|quoi faire|ou en est|ou en sommes|en attente|comment (deposer|publier|valider))\b"
)
CONSIGNES_CIRCUIT = {
    "comment", "circuit", "guide", "deposer", "depot", "publier", "etape", "etapes", "corriger",
    "valider", "soumettre", "transmettre", "workflow", "avancement", "progression", "etat",
}
PLURIELS_ETAPES = {"brouillons", "suspendus", "suspendues", "retires", "retirees"}
INDICES_LISTE = {
    "liste", "lister", "listes", "documents", "document", "textes", "texte", "quels", "quelles",
    "montre", "affiche", "afficher", "combien", "tous", "toutes", "ceux", "celles", "et",
}
PAGINATION = re.compile(
    r"\b(voir plus|afficher plus|affiche plus|montre plus|montrer plus|plus de resultats|la suite|"
    r"les suivants?|page suivante|suivants?|encore)\b"
)

# Mots que la correction de fautes peut viser (jamais les mots courts, jamais le texte libre).
_CIBLES = sorted(
    {
        m
        for ensemble in (
            MOTS_EXPORT, MOTS_CIRCUIT, MOTS_ACCUEIL, MOTS_VIGUEUR, MOTS_PUBLIES, MOTS_CATEGORIES,
            MOTS_JURIDIQUES, MOTS_NON_JURIDIQUES, MOTS_TOUS, {"texte", "textes"}, set(MOTS_ETAPES),
        )
        for m in ensemble
        if len(m) >= 5
    }
)
_CONNUS = VOCABULAIRE | set(MOTS_ETAPES)


def _corriger(jeton):
    if len(jeton) < 5 or not jeton.isalpha() or jeton in _CONNUS:
        return jeton
    proches = get_close_matches(jeton, _CIBLES, n=1, cutoff=0.84)
    if proches and proches[0][0] == jeton[0] and abs(len(proches[0]) - len(jeton)) <= 2:
        return proches[0]
    return jeton


def analyser(message):
    n_original = comprehension.nettoyer(normaliser(message))
    n_brut = comprehension.reecrire(n_original)
    t = []
    corrections = []
    for jeton in mots(n_brut):
        corrige = _corriger(jeton)
        if corrige != jeton:
            corrections.append((jeton, corrige))
        t.append(corrige)
    ts = set(t)
    n = " ".join(t)

    if re.search(r"\bnon\s+juridiques?\b", n) or ts & MOTS_NON_JURIDIQUES:
        portee = "non_juridiques"
    elif ts & MOTS_VIGUEUR:
        portee = "vigueur"
    elif ts & MOTS_PUBLIES:
        portee = "publies"
    elif ts & MOTS_CATEGORIES:
        portee = "categories"
    elif ts & MOTS_JURIDIQUES or ts & {"texte", "textes"}:
        portee = "juridiques"
    elif ts & MOTS_TOUS:
        portee = "tous"
    else:
        portee = None
    if portee == "publies" and (ts & {"texte", "textes"} or ts & MOTS_JURIDIQUES):
        portee = "publies_juridiques"

    fmt = None
    if "pdf" in ts and not ts & {"word", "docx"}:
        fmt = "pdf"
    elif ts & {"word", "docx"} and "pdf" not in ts:
        fmt = "docx"

    # « documents en validation », « les brouillons » : liste filtrée par étape du circuit (et non guide).
    etape = None
    mots_etape = set()
    if "attente" not in ts and "a traiter" not in n:
        for mot, code in MOTS_ETAPES.items():
            if mot in ts:
                etape, mots_etape = code, {mot}
                break
        guide = bool(ts & CONSIGNES_CIRCUIT) or "que dois" in n or "ou en est" in n
        if etape and (guide or not (ts & INDICES_LISTE or ts & PLURIELS_ETAPES)):
            etape, mots_etape = None, set()

    ordinal = None
    for jeton in t:
        if jeton in ORDINAUX:
            ordinal = ORDINAUX[jeton]
            break
    if ordinal is None:
        m = re.match(r"^\s*(?:le\s+|la\s+|n\s*|numero\s+|no\s+)?(\d{1,2})\s*[.)?!]*\s*$", n_brut)
        if m is None:
            m = re.search(r"\b(?:le|la|numero|n)\s+(\d{1,2})\b(?![-/]\d)", n_brut)
        if m and int(m.group(1)) > 0:
            ordinal = int(m.group(1))

    attribut = comprehension.attribut(n_original)
    interrogatif = comprehension.interrogatif(n_original)
    question = bool(attribut and interrogatif)
    sujet = [j for j in t if not (question and j in comprehension.QUESTION_MOTS)]

    return {
        "normalise": n,
        "portee": portee,
        "terme": " ".join(
            j for j in sujet if j not in VOCABULAIRE and j not in mots_etape and (len(j) > 2 or j.isdigit()) and len(j) > 1
        ),
        "format": fmt,
        "etape": etape,
        "ordinal": ordinal,
        "suite": bool(re.match(r"^(et|ensuite|alors|pareil|idem)\b", n)) or "aussi" in ts,
        "suite_liste": len(t) <= 6 and bool(PAGINATION.search(n)),
        "export": bool(ts & MOTS_EXPORT),
        "circuit": (bool(ts & MOTS_CIRCUIT) or bool(PHRASES_CIRCUIT.search(n))) and etape is None,
        "accueil": bool(ts & MOTS_ACCUEIL),
        "remerciement": "merci" in ts,
        "corrections": corrections,
        "cible": None,
        "decalage": 0,
        "original": n_original,
        "attribut": attribut,
        "interrogatif": interrogatif,
        "bavardage": comprehension.bavardage(n_original),
        "compter": "combien" in ts,
        "limite_n": comprehension.limite_n(n_brut),
        "affirmatif": comprehension.affirmatif(n_original),
    }