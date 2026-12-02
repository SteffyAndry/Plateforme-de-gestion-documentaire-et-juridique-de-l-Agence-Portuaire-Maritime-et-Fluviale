"""Agent Questions : répond en une phrase à une question sur un document précis (« qui a émis… », « est-il en vigueur ? »)."""
import re

from . import donnees
from .langage import normaliser

LIBELLES = {
    "objet": "Objet",
    "autorite": "Autorité émettrice",
    "domaine": "Domaine",
    "langue": "Langue",
    "source": "Source",
    "date_texte": "Date du texte",
    "date_publication": "Date de publication officielle",
    "entree_vigueur": "Entrée en vigueur",
    "statut": "Statut juridique",
    "publication": "Publication",
    "etape": "Étape du circuit",
    "type": "Type de texte",
    "numero": "Numéro",
}
NATURE_ATTRIBUT = {
    "objet": "L'objet",
    "autorite": "L'autorité émettrice",
    "domaine": "Le domaine",
    "langue": "La langue",
    "source": "La source",
    "date_texte": "La date du texte",
    "date_publication": "La date de publication officielle",
    "entree_vigueur": "L'entrée en vigueur",
    "statut": "Le statut juridique",
    "publication": "La publication",
    "etape": "L'étape du circuit",
    "type": "Le type de texte",
    "numero": "Le numéro",
}


def _relations(element, original):
    lignes = element["relations"]
    for racine in ("modifi", "abrog", "complet", "appliqu"):
        if racine in original:
            filtrees = [l for l in lignes if racine in normaliser(l)]
            if filtrees:
                return filtrees
            break
    return lignes


def formuler(attribut, element, original):
    """Phrase de réponse (Markdown) pour `attribut` à partir de la fiche `element`."""
    titre = element["titre"]
    valeurs = {libelle: valeur for libelle, valeur in element["champs"] if valeur != "—"}

    if attribut == "relations":
        lignes = _relations(element, original)
        if not lignes:
            return f"**{titre}** n'a aucune relation juridique enregistrée (ou les textes liés ne vous sont pas accessibles)."
        return f"Relations juridiques de **{titre}** :\n\n" + "\n".join(f"- {l}" for l in lignes)

    # Questions fermées : « est-il en vigueur ? », « est-il abrogé ? », « est-il publié ? »
    if attribut == "statut":
        statut = valeurs.get("Statut juridique", "")
        if not statut:
            return f"Le statut juridique de **{titre}** n'est pas renseigné."
        if re.search(r"abroge", original):
            oui = "abrog" in normaliser(statut)
            return (f"Oui, **{titre}** est abrogé" if oui else f"Non, **{titre}** n'est pas abrogé") + f" (statut : {statut})."
        if re.search(r"vigueur|applicable|valable", original) and not re.search(r"quel est le statut|statut juridique", original):
            oui = "(applicable)" in statut
            nettoye = statut.replace(" (applicable)", "")
            depuis = valeurs.get("Entrée en vigueur")
            if oui:
                return f"Oui, **{titre}** est en vigueur (statut : {nettoye}" + (f", depuis le {depuis}" if depuis else "") + ")."
            return f"Non, **{titre}** n'est pas considéré comme applicable (statut : {nettoye})."
        return f"Le statut juridique de **{titre}** est : **{statut.replace(' (applicable)', '')}**" + (" (applicable)." if "(applicable)" in statut else ".")

    if attribut == "publication":
        publication = valeurs.get("Publication")
        if publication and publication.startswith("Publié"):
            return f"Oui, **{titre}** est publié sur le portail ({publication})."
        if publication:
            return f"Non, **{titre}** n'est pas actuellement publié ({publication})."
        return f"Non, **{titre}** n'est pas publié sur le portail public."

    libelle = LIBELLES.get(attribut)
    valeur = valeurs.get(libelle) if libelle else None
    if attribut == "objet" and not valeur:
        valeur = valeurs.get("Titre officiel") or None
    if not valeur:
        return (
            f"{NATURE_ATTRIBUT.get(attribut, 'Cette information')} de **{titre}** n'est pas renseigné(e) "
            "(c'est le cas pour de nombreux documents non juridiques)."
        )
    return f"{NATURE_ATTRIBUT[attribut]} de **{titre}** : {valeur}"


def repondre(utilisateur, analyse, contexte):
    contexte = contexte or {}
    attribut = analyse["attribut"]
    original = analyse["original"]
    cible = analyse.get("cible")
    terme = analyse["terme"]
    if not cible and not terme:
        cible = contexte.get("cible")  # « Quelle autorité l'a émis ? » juste après une fiche

    if cible:
        doc = donnees.document_par_public_id(utilisateur, cible)
        if doc is None:
            return "Ce document n'est plus accessible.", {}
    else:
        documents, total = donnees.selectionner(utilisateur, "tous", terme, limite=5)
        if total == 0:
            return f"Je ne trouve aucun document accessible correspondant à « {terme} ».", {}
        if total > 1:
            lignes = [f"Plusieurs documents correspondent à « {terme} » ({total}). Lequel voulez-vous dire ? Répondez par exemple *« le premier »* ou *« 2 »* :", ""]
            lignes += [f"{rang}. {d.titre}" for rang, d in enumerate(documents, start=1)]
            if total > len(documents):
                lignes += ["", f"_… et {total - len(documents)} autre(s) : précisez avec un mot du titre ou le numéro du texte._"]
            return "\n".join(lignes), {
                "portee": "tous", "terme": terme, "ids": [str(d.public_id) for d in documents],
                "action": "question", "attribut": attribut,
            }
        doc = documents[0]

    pubs = donnees.publications([doc.pk])
    element = donnees.fiche(doc, pubs.get(doc.pk), utilisateur, detail=(attribut == "relations"))
    reponse = formuler(attribut, element, original)
    reponse += "\n\n_Dites « informations sur ce document » pour la fiche complète._"
    return reponse, {"portee": "tous", "terme": terme, "cible": str(doc.public_id)}