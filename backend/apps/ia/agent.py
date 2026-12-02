"""Routeur de l'assistant JDoc : comprend la phrase, choisit l'agent (consultation, questions, export, circuit).

Aucun service externe : tout est calculé localement à partir de la base et des règles du projet.
"""
import re
from difflib import get_close_matches

from . import agent_circuit, agent_consultation, agent_export, agent_questions, comprehension, langage

MENU = """Vous pouvez m'écrire comme à un collègue, par exemple :

**📚 Consulter**
- *« Peux-tu me donner la liste des textes juridiques ? »*
- *« Quels sont les textes actuellement en vigueur ? »* · *« Montre-moi les décrets de 2021 »*
- *« Combien de documents sont publiés ? »* · *« Quel est le dernier texte publié ? »*

**❓ Poser une question sur un document**
- *« De quoi parle le décret 2017-342 ? »* · *« Qui a émis la loi portant code des ports ? »*
- *« Est-ce que le décret 2017-342 est encore en vigueur ? »* · *« Quels textes modifient ce décret ? »*

**📄 Exporter (Word ou PDF)**
- *« Exporte les textes en vigueur en PDF »* · *« Peux-tu me télécharger ce document en Word ? »*

**🧭 Circuit de validation**
- *« Comment déposer et publier un document ? »* · *« Que dois-je traiter ? »* · *« Où en est l'arrêté sur la sécurité des quais ? »*

**💬 Suite de la conversation**
- *« Voir plus »* · *« Et les non juridiques ? »* · *« Et en 2021 ? »* · *« Le deuxième »* · *« Oui »*"""


BAVARDAGE = {
    "ca_va": "Je vais bien, merci ! Que puis-je faire pour vous ? Par exemple : *« Combien de textes en vigueur avons-nous ? »*",
    "identite": "Je suis l'assistant de JDoc APMF. Je consulte vos documents selon vos droits, je réponds à vos questions sur un texte, "
                "je les exporte en Word ou PDF et je vous guide dans le circuit de validation.\n\n{menu}",
    "aide": "Avec plaisir ! {menu}",
    "adieu": "Au revoir, et à bientôt !",
}


def _fusionner_termes(ancien, nouveau):
    """« et en 2021 ? » remplace l'année précédente mais garde les autres filtres."""
    annees = re.compile(r"^(19|20)\d\d$")
    if any(annees.match(j) for j in nouveau.split()):
        ancien = " ".join(j for j in ancien.split() if not annees.match(j) and j not in ("depuis", "apres", "avant", "entre"))
    return " ".join(x for x in (ancien, nouveau) if x).strip()


def _note_corrections(analyse):
    if not analyse["corrections"]:
        return ""
    paires = ", ".join(f"« {a} » → « {b} »" for a, b in analyse["corrections"][:3])
    return f"\n\n_J'ai corrigé : {paires}._"


def _suggestions(message):
    """Phrases d'exemple proches de ce que l'utilisateur a écrit."""
    exemples = {langage.normaliser(e): e for e in comprehension.EXEMPLES}
    proches = get_close_matches(langage.normaliser(message), list(exemples), n=3, cutoff=0.3)
    choix = [exemples[p] for p in proches] or comprehension.EXEMPLES[:3]
    return "\n".join(f"- *« {c} »*" for c in choix)


def repondre(utilisateur, message, contexte=None):
    """Retourne (texte_markdown, liste_d_appels). Le contexte sert aux suites de conversation."""
    ctx = dict(contexte or {})
    analyse = langage.analyser(message)
    ids = ctx.get("ids") or []
    # Une simple désignation (« le deuxième », « exporte le 3 ») ne contient ni mot de recherche ni filtre.
    reste = [j for j in analyse["terme"].split() if j != str(analyse["ordinal"])]
    designation = not (reste or analyse["portee"] or analyse["etape"])

    # 0. « Oui » après une proposition (par exemple après un comptage : « Voulez-vous voir la liste ? »).
    if analyse["affirmatif"] and ctx.get("en_attente") == "liste":
        analyse.update(
            portee=ctx.get("portee"), terme=ctx.get("terme", ""), etape=ctx.get("etape"),
            compter=False, export=False, circuit=False,
        )

    # 1. Désignation d'un résultat de la liste précédente : « le deuxième », « 3 », « exporte le 2 ».
    elif analyse["ordinal"] is not None and ids and designation:
        position = len(ids) if analyse["ordinal"] == -1 else analyse["ordinal"]
        if not 1 <= position <= len(ids):
            return f"La liste précédente ne contient que {len(ids)} résultat(s).", [{"outil": "agent_consultation", "arguments": ctx}]
        analyse["cible"] = ids[position - 1]
        analyse["terme"] = ""
        if ctx.get("action") == "circuit" and not analyse["export"]:
            analyse["circuit"] = True
        if ctx.get("action") == "question" and not analyse["export"]:
            analyse["attribut"] = analyse["attribut"] or ctx.get("attribut")
            analyse["interrogatif"] = True

    # 2. « Voir plus » : page suivante de la dernière liste.
    elif analyse["suite_liste"] and ctx.get("portee") and ctx.get("pas"):
        analyse.update(
            portee=ctx["portee"], terme=ctx.get("terme", ""), etape=ctx.get("etape"),
            decalage=int(ctx.get("decalage", 0)) + int(ctx["pas"]), export=False, circuit=False,
        )

    # 3. « Et les non juridiques ? », « Et en 2021 ? » : on garde les filtres précédents.
    elif analyse["suite"] and not analyse["export"] and not analyse["circuit"] and (
        analyse["portee"] or analyse["terme"] or analyse["etape"]
    ):
        analyse["terme"] = _fusionner_termes(ctx.get("terme", ""), analyse["terme"])
        analyse["portee"] = analyse["portee"] or ctx.get("portee")
        analyse["etape"] = analyse["etape"] or ctx.get("etape")

    # Question sur un document précis : un sujet (mots du titre, désignation ou document en cours) est nécessaire.
    sujet = bool(analyse["terme"] or analyse["cible"] or ctx.get("cible"))
    question = bool(analyse["attribut"] and analyse["interrogatif"] and sujet and not analyse["export"])

    if analyse["export"]:
        texte, ctx_suivant = agent_export.repondre(utilisateur, analyse, ctx)
        nom = "agent_export"
    elif question:
        texte, ctx_suivant = agent_questions.repondre(utilisateur, analyse, ctx)
        nom = "agent_questions"
    elif analyse["circuit"]:
        texte, ctx_suivant = agent_circuit.repondre(utilisateur, analyse)
        nom = "agent_circuit"
    elif analyse["portee"] or analyse["terme"] or analyse["etape"] or analyse["cible"]:
        texte, ctx_suivant = agent_consultation.repondre(utilisateur, analyse)
        nom = "agent_consultation"
    elif analyse["remerciement"]:
        return "Avec plaisir ! Posez-moi une autre question quand vous voulez.", []
    elif analyse["bavardage"]:
        return BAVARDAGE[analyse["bavardage"]].replace("{menu}", MENU), []
    elif analyse["accueil"]:
        return f"Bonjour ! Je suis l'assistant de JDoc APMF. {MENU}", []
    else:
        return (
            "Je n'ai pas bien compris votre phrase. Voulez-vous dire quelque chose comme :\n\n"
            f"{_suggestions(message)}\n\nÉcrivez *« aide »* pour voir tout ce que je sais faire.",
            [],
        )

    return texte + _note_corrections(analyse), [{"outil": nom, "arguments": ctx_suivant}]