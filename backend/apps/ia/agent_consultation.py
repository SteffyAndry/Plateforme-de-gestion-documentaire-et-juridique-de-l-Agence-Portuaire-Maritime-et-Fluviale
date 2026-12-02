"""Agent Consultation : listes de documents, filtres, catégories, textes en vigueur et fiches."""
from django.db.models import Count

from apps.accounts import policy

from . import donnees

LIMITE_AFFICHAGE = 25

_COLONNES = {
    "juridiques": [
        ("Code", "code"), ("Type", "type"), ("N°", "numero"), ("Année", "annee"),
        ("Titre officiel", "titre_officiel"), ("Statut", "statut"), ("Publication", "publication"),
    ],
    "vigueur": [
        ("Code", "code"), ("Type", "type"), ("N°", "numero"), ("Année", "annee"),
        ("Titre officiel", "titre_officiel"), ("Statut", "statut"), ("En vigueur depuis", "entree_vigueur"),
    ],
    "non_juridiques": [
        ("Titre", "titre"), ("Référence", "reference"), ("Catégorie", "categorie"),
        ("Service", "service"), ("Étape", "etape"), ("Publication", "publication"),
    ],
    "publies": [
        ("Titre", "titre"), ("Type", "type"), ("N°", "numero"), ("Catégorie", "categorie"),
        ("Publié le", "date_publication"),
    ],
    "publies_juridiques": [
        ("Code", "code"), ("Type", "type"), ("N°", "numero"), ("Année", "annee"),
        ("Titre officiel", "titre_officiel"), ("Statut", "statut"), ("Publié le", "date_publication"),
    ],
    "tous": [
        ("Titre", "titre"), ("Nature", "nature"), ("Catégorie", "categorie"),
        ("Étape", "etape"), ("Publication", "publication"),
    ],
}
COLONNES = {cle: [("#", "rang")] + colonnes for cle, colonnes in _COLONNES.items()}
FILTRES_JURIDIQUES = {"type", "statut", "autorité", "domaine"}
NOMS = {
    "juridiques": "textes juridiques",
    "non_juridiques": "documents non juridiques",
    "publies": "documents publiés",
    "vigueur": "textes en vigueur",
    "publies_juridiques": "textes juridiques publiés",
    "tous": "documents",
}
NOMS_SINGULIER = {
    "juridiques": "texte juridique",
    "non_juridiques": "document non juridique",
    "publies": "document publié",
    "publies_juridiques": "texte juridique publié",
    "vigueur": "texte en vigueur",
    "tous": "document",
}


def fiche_markdown(element):
    lignes = [f"### {element['titre']}", ""]
    for libelle, valeur in element["champs"]:
        if valeur != "—":
            lignes.append(f"- **{libelle}** : {valeur}")
    if element["relations"]:
        lignes += ["", "**Relations juridiques**"] + [f"- {r}" for r in element["relations"]]
    return "\n".join(lignes)


def categories(utilisateur):
    lignes = (
        policy.queryset_visible(utilisateur)
        .values("categorie__libelle")
        .annotate(n=Count("pk"))
        .order_by("-n")
    )
    donnees_cat = [
        {"categorie": l["categorie__libelle"] or "Sans catégorie", "nombre": l["n"]} for l in lignes
    ]
    if not donnees_cat:
        return "Aucun document n'est accessible pour votre compte."
    tableau = donnees.tableau([("Catégorie", "categorie"), ("Documents", "nombre")], donnees_cat)
    return (
        "**Catégories des documents que vous pouvez consulter**\n\n"
        f"{tableau}\n\n"
        "Pour voir les documents d'une catégorie : *« documents de la catégorie … »*."
    )


def _fiche(utilisateur, doc, contexte):
    pubs = donnees.publications([doc.pk])
    element = donnees.fiche(doc, pubs.get(doc.pk), utilisateur, detail=True)
    texte = (
        fiche_markdown(element)
        + "\n\nVous pouvez demander : *« exporte-le en Word »* ou *« exporte-le en PDF »*."
    )
    return texte, {**contexte, "cible": str(doc.public_id), "ids": [str(doc.public_id)], "action": "fiche"}


def repondre(utilisateur, analyse):
    cible = analyse.get("cible")
    if cible:
        doc = donnees.document_par_public_id(utilisateur, cible)
        if doc is None:
            return "Ce document n'est plus accessible.", {}
        return _fiche(utilisateur, doc, {"portee": "tous", "terme": ""})

    portee = analyse["portee"]
    terme = analyse["terme"]
    etape = analyse.get("etape")
    decalage = int(analyse.get("decalage") or 0)

    if portee == "categories" and not terme and not etape:
        return categories(utilisateur), {"portee": "tous", "terme": ""}
    if portee in (None, "categories"):
        portee = "tous"

    documents, total, resume = donnees.selectionner_avec_filtres(
        utilisateur, portee, terme, limite=LIMITE_AFFICHAGE, decalage=decalage, etape=etape
    )
    # Un filtre propre aux textes juridiques (type, statut, autorité, domaine) : on affiche le tableau des textes.
    affichage = portee
    if portee == "tous" and any(r.split(" :")[0] in FILTRES_JURIDIQUES for r in resume):
        affichage = "juridiques"
    titre = donnees.PORTEES[affichage] + (" — " + " · ".join(resume) if resume else "")
    contexte = {"portee": portee, "terme": terme, "etape": etape}

    if analyse.get("compter"):
        qualif = f" ({' · '.join(resume)})" if resume else ""
        if total == 0:
            return f"Il n'y a **aucun** résultat parmi les {NOMS[affichage]} que vous pouvez consulter{qualif}.", contexte
        nom = NOMS_SINGULIER[affichage] if total == 1 else NOMS[affichage]
        return (
            f"Il y a **{total}** {nom}{qualif}.\n\nVoulez-vous voir {'le détail' if total == 1 else 'la liste'} ? Répondez *« oui »*.",
            {**contexte, "en_attente": "liste"},
        )

    if total == 0:
        return (
            f"**{titre}** : aucun résultat parmi les documents que vous avez le droit de consulter.\n\n"
            "Essayez avec d'autres mots, ou demandez *« aide »* pour voir ce que je sais faire.",
            contexte,
        )
    if not documents:
        return (
            f"**{titre}** : il n'y a plus de résultats ({total} au total).",
            {**contexte, "decalage": max(decalage - LIMITE_AFFICHAGE, 0), "pas": LIMITE_AFFICHAGE},
        )
    limite_n = analyse.get("limite_n")
    if limite_n:
        documents = documents[:limite_n]
        if limite_n == 1:
            return _fiche(utilisateur, documents[0], contexte)
        titre += f" — les {len(documents)} plus récents"
    elif total == 1 and (terme or etape) and decalage == 0:
        return _fiche(utilisateur, documents[0], contexte)

    pubs = donnees.publications([d.pk for d in documents])
    resumes = []
    for rang, doc in enumerate(documents, start=1):
        ligne = donnees.fiche(doc, pubs.get(doc.pk), utilisateur)["resume"]
        ligne["rang"] = rang
        resumes.append(ligne)

    affiches = len(documents)
    morceaux = [
        f"**{titre}** — {total if not limite_n else f'{affiches} sur {total}'} résultat(s)",
        "",
        donnees.tableau(COLONNES[affichage], resumes),
        "",
    ]
    fin = decalage + len(documents)
    if total > len(documents) and not limite_n:
        morceaux.append(f"_Résultats {decalage + 1} à {fin} sur {total}._" + (" Dites *« voir plus »* pour la suite." if fin < total else ""))
        morceaux.append("")
    morceaux.append(
        "Pour un résultat de la liste : *« informations sur le 2 »*, *« où en est le 3 »* ou *« exporte le 1 en PDF »*. "
        "Pour tout obtenir : *« exporte-les en Word »*."
    )
    suivant = {
        **contexte,
        "decalage": decalage,
        "pas": LIMITE_AFFICHAGE,
        "ids": [str(d.public_id) for d in documents],
        "action": "fiche",
    }
    return "\n".join(morceaux), suivant