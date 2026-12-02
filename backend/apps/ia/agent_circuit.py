"""Agent Circuit : guide l'utilisateur dans le circuit de validation, du dépôt à la publication.

Il conseille mais n'exécute jamais une action : la validation reste humaine.
Les règles (qui peut faire quoi, à quelle étape) sont lues directement dans apps.workflow.services.
"""
import re

from apps.accounts import roles
from apps.workflow import services as wf
from apps.workflow.models import WorkflowInstance

from . import donnees

Etat = WorkflowInstance.Etat

GUIDE_JURIDIQUE = """### Circuit d'un texte juridique
Brouillon → Préparation → Vérification juridique → Validation → Publication

1. **Dépôt** : déposez le document depuis la page de dépôt du menu *Documents*. Il démarre en *Brouillon*.
2. **Préparation** : « Commencer la préparation », puis complétez la fiche juridique : numéro, titre officiel, date du texte, autorité émettrice, source, et le statut juridique proposé.
3. **Vérification** : « Envoyer en vérification juridique » (la fiche doit être complète ; elle n'est plus modifiable ensuite), puis « Terminer la vérification ». En cas de problème : « Retourner pour correction », avec un motif.
4. **Validation** (responsable du Service juridique) : « Valider le texte » (version et statut juridique), puis « Publier sur le portail public ».
5. **Conditions de publication** : version validée, statut juridique qui autorise la publication, niveau de confidentialité « Public ».
6. **Après publication** : le responsable peut suspendre, lever la suspension ou retirer (motif obligatoire).
"""

GUIDE_STANDARD = """### Circuit d'un document non juridique (GED standard)
Brouillon → Préparation → Validation → Publication

1. **Dépôt** : déposez le document depuis la page de dépôt du menu *Documents*. Il démarre en *Brouillon*.
2. **Préparation** : « Commencer la préparation », puis **enregistrez les informations complémentaires** du document (obligatoire avant la transmission).
3. **Transmission** : « Transmettre au responsable juridique ».
4. **Validation** (responsable du Service juridique) : « Valider le document », puis « Publier sur le portail public ».
5. **Condition de publication** : niveau de confidentialité « Public » et dernière version validée.
6. En cas de problème, le responsable utilise « Retourner pour correction » (motif obligatoire) ; vous reprenez alors la préparation.
"""


def _roles_txt(ensemble):
    return " ou ".join(roles.ROLES.get(r, r) for r in sorted(ensemble))


def _table(transitions):
    lignes = ["| Action | À l'étape | Qui | Résultat |", "|---|---|---|---|"]
    for t in transitions:
        departs = ", ".join(e.label for e in Etat if e in t.departs)
        arrivee = Etat(t.arrivee).label if t.arrivee else "reste à « Validation »"
        lignes.append(f"| {t.libelle} | {departs} | {_roles_txt(t.roles)} | {arrivee} |")
    return "\n".join(lignes)


def guide_general(utilisateur, portee=None):
    mes_roles = roles.roles_de(utilisateur)
    if portee == "non_juridiques":
        ordre = ["standard"]
    elif portee in ("juridiques", "vigueur"):
        ordre = ["juridique"]
    elif mes_roles & wf.JURIDIQUES:
        ordre = ["juridique", "standard"]
    else:
        ordre = ["standard", "juridique"]

    blocs = []
    for nature in ordre:
        if nature == "juridique":
            blocs.append(GUIDE_JURIDIQUE + "\n**Qui peut faire quoi**\n\n" + _table(wf.TRANSITIONS))
        else:
            blocs.append(GUIDE_STANDARD + "\n**Qui peut faire quoi**\n\n" + _table(wf.TRANSITIONS_STANDARD))
    blocs.append(
        "Pour savoir où en est un document : *« où en est le décret 2020-12 ? »*. "
        "Pour voir ce qui vous attend : *« que dois-je traiter ? »*."
    )
    return "\n\n".join(blocs)


def etat_document(utilisateur, doc):
    d = wf.detail(doc, utilisateur)
    publie = d["etat"] == Etat.PUBLIE
    barre = " → ".join(
        ("✅ " if (i < d["position"] or (publie and i <= d["position"])) else "🔵 " if i == d["position"] else "⬜ ")
        + e["libelle"]
        for i, e in enumerate(d["etapes"])
    )
    nature = "juridique" if d["est_juridique"] else "GED standard"
    lignes = [
        f"### {doc.titre}",
        f"**Circuit {nature}** — étape actuelle : **{d['etat_libelle']}**",
        "",
        barre,
        "",
    ]

    if d["alerte"]:
        motif = next((h["commentaire"] for h in reversed(d["historique"]) if h["commentaire"]), "")
        lignes.append(f"⚠️ État particulier : **{d['etat_libelle']}**." + (f" Motif : {motif}" if motif else ""))
        lignes.append("")

    if d["actions"]:
        lignes.append("**Ce que vous pouvez faire maintenant** (bloc « Circuit de validation » de la fiche du document) :")
        for a in d["actions"]:
            ligne = f"- **{a['libelle']}**"
            if a["motif_obligatoire"]:
                ligne += " — motif obligatoire"
            if a["bloquee"]:
                ligne += f" — ⛔ bloquée : {a['raison']}"
            lignes.append(ligne)
    else:
        lignes.append("Vous n'avez pas d'action à faire sur ce document à cette étape.")
    lignes.append("")

    transitions = wf.TRANSITIONS if doc.est_juridique else wf.TRANSITIONS_STANDARD
    suivantes = [t for t in transitions if Etat(d["etat"]) in t.departs]
    if suivantes:
        lignes.append("**Qui agit à cette étape**")
        for t in suivantes:
            lignes.append(f"- « {t.libelle} » : {_roles_txt(t.roles)}")
        lignes.append("")

    if d["lacunes"]:
        lignes.append("**À compléter** : " + " ; ".join(d["lacunes"]) + ".")
        lignes.append("")
    if d["etat"] == Etat.VALIDATION and d["validation_en_attente"]:
        lignes.append(
            "La version (et, pour un texte juridique, le statut) n'est pas encore validée : "
            "le responsable doit d'abord « Valider », puis « Publier »."
        )
        lignes.append("")
    if d["publication"]:
        p = d["publication"]
        lignes.append(f"**Publication** : {donnees.ETATS_PUBLICATION.get(p['etat'], p['etat'])}.")
        lignes.append("")
    if d["historique"]:
        lignes.append("**Dernières étapes**")
        for h in d["historique"][-3:]:
            date = h["date"].strftime("%d/%m/%Y") if h["date"] else ""
            ligne = f"- {date} : {h['de'] or '—'} → {h['vers']} par {h['acteur']}"
            if h["commentaire"]:
                ligne += f" ({h['commentaire']})"
            lignes.append(ligne)
    return "\n".join(lignes).strip()


def a_traiter(utilisateur):
    groupes = [g for g in wf.file_a_traiter(utilisateur) if g["elements"]]
    if not groupes:
        return "Rien à traiter pour vous pour le moment. Demandez *« comment déposer un document ? »* pour le guide."
    lignes = ["**À traiter pour vous**", ""]
    for g in groupes:
        lignes.append(f"**{g['titre']}** ({len(g['elements'])})")
        for e in g["elements"][:5]:
            numero = f" — n° {e['numero']}" if e["numero"] else ""
            lignes.append(f"- {e['titre']}{numero}")
        reste = len(g["elements"]) - 5
        if reste > 0:
            lignes.append(f"- … et {reste} autre(s)")
        lignes.append("")
    lignes.append("Demandez *« où en est … »* pour le détail d'un document.")
    return "\n".join(lignes)


def repondre(utilisateur, analyse):
    cible = analyse.get("cible")
    if cible:
        doc = donnees.document_par_public_id(utilisateur, cible)
        if doc is None:
            return "Ce document n'est plus accessible.", {}
        return etat_document(utilisateur, doc), {"portee": "tous", "terme": "", "cible": str(doc.public_id)}

    terme = analyse["terme"]
    prefixe = ""
    if terme:
        documents, total = donnees.selectionner(utilisateur, "tous", terme, limite=5)
        if total == 1:
            return etat_document(utilisateur, documents[0]), {
                "portee": "tous", "terme": terme, "cible": str(documents[0].public_id),
            }
        if total > 1:
            lignes = [
                f"Plusieurs documents correspondent à « {terme} » ({total}). Dites par exemple *« le premier »* ou *« 2 »* :",
                "",
            ]
            lignes += [f"{rang}. {d.titre}" for rang, d in enumerate(documents, start=1)]
            if total > len(documents):
                lignes += ["", f"_… et {total - len(documents)} autre(s) : précisez avec un mot du titre ou le numéro du texte._"]
            return "\n".join(lignes), {
                "portee": "tous", "terme": terme, "ids": [str(d.public_id) for d in documents], "action": "circuit",
            }
        prefixe = f"Aucun document accessible ne correspond à « {terme} ».\n\n"

    if re.search(r"(a traiter|tache|que dois|quoi faire|en attente)", analyse["normalise"]):
        return prefixe + a_traiter(utilisateur), {}
    return prefixe + guide_general(utilisateur, analyse["portee"]), {}