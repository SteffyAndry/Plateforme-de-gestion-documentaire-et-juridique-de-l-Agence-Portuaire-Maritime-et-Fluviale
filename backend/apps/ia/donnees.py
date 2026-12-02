"""Accès aux données JDoc pour les agents : sélection, recherche et fiches (toujours filtrés par policy)."""
import logging
import re
from datetime import date, datetime

from django.db.models import F, Q
from django.utils import timezone

from apps.accounts import policy
from apps.accounts.policy import Action
from apps.ged.models import Document
from apps.publication.models import Publication
from apps.referentiels.codes import code_document
from apps.referentiels.models import Autorite, Domaine, Langue, StatutJuridique, TypeTexte

import uuid

from apps.workflow.models import WorkflowInstance

from . import filtres as filtres_mod
from .langage import mots, normaliser

logger = logging.getLogger(__name__)

PORTEES = {
    "juridiques": "Textes juridiques",
    "non_juridiques": "Documents non juridiques",
    "publies": "Documents publiés",
    "publies_juridiques": "Textes juridiques publiés",
    "vigueur": "Textes en vigueur",
    "tous": "Tous les documents",
}
SELECT = (
    "texte_juridique__type_texte",
    "texte_juridique__statut",
    "texte_juridique__autorite",
    "texte_juridique__domaine",
    "texte_juridique__langue",
    "categorie",
    "service",
    "niveau_confidentialite",
    "type_document",
    "workflow",
    "version_courante",
)
LIMITE_RECHERCHE = 3000
LIMITE_EXPORT = 500
ETATS_PUBLICATION = {"PUBLIE": "Publié", "SUSPENDU": "Suspendu", "RETIRE": "Retiré"}


# --------------------------------------------------------------------------- #
# Sélection
# --------------------------------------------------------------------------- #

def base(utilisateur, portee):
    qs = policy.queryset_visible(utilisateur)
    if portee == "juridiques":
        qs = qs.filter(est_juridique=True)
    elif portee == "non_juridiques":
        qs = qs.filter(est_juridique=False)
    elif portee == "publies":
        qs = qs.filter(
            pk__in=Publication.objects.filter(etat=Publication.Etat.PUBLIE).values("document_id")
        )
    elif portee == "publies_juridiques":
        qs = qs.filter(
            est_juridique=True,
            pk__in=Publication.objects.filter(etat=Publication.Etat.PUBLIE).values("document_id"),
        )
    elif portee == "vigueur":
        aujourdhui = timezone.localdate()
        qs = qs.filter(
            est_juridique=True, texte_juridique__statut__est_applicable=True
        ).filter(
            Q(texte_juridique__date_entree_vigueur__isnull=True)
            | Q(texte_juridique__date_entree_vigueur__lte=aujourdhui)
        )
    qs = qs.select_related(*SELECT)
    if portee in ("juridiques", "vigueur"):
        return qs.order_by(F("texte_juridique__date_texte").desc(nulls_last=True), "-date_integration")
    return qs.order_by("-date_integration")


def _texte_recherche(doc):
    t = getattr(doc, "texte_juridique", None)
    morceaux = [
        doc.titre,
        doc.reference,
        doc.type_document.libelle,
        doc.categorie.libelle if doc.categorie else "",
    ]
    if t is not None:
        morceaux += [
            t.numero,
            t.titre_officiel,
            str(t.annee or ""),
            t.type_texte.libelle,
            (t.objet or "")[:400],
        ]
    infos = (doc.metadonnees_ext or {}).get("informations_complementaires")
    if isinstance(infos, dict):
        morceaux += [str(v) for v in infos.values() if v]
    return " ".join(str(m) for m in morceaux if m)


def rechercher(qs, terme):
    jetons = mots(terme)
    documents = list(qs[:LIMITE_RECHERCHE])
    if not jetons:
        return documents
    trouves = []
    for doc in documents:
        meule = normaliser(_texte_recherche(doc))
        if all(j in meule for j in jetons):
            trouves.append(doc)
    return trouves


ETATS_VALIDES = {etat.value for etat in WorkflowInstance.Etat}


def _executer(qs, filtres, jetons):
    qs_filtre = filtres_mod.appliquer(qs, filtres) if filtres else qs
    texte = " ".join(jetons)
    if texte:
        documents = rechercher(qs_filtre, texte)
        return documents, len(documents)
    return qs_filtre, qs_filtre.count()


def selectionner_avec_filtres(utilisateur, portee, terme="", limite=None, decalage=0, etape=None):
    """Retourne (documents, total, résumé_des_filtres).

    Les filtres (type, statut, autorité, domaine, catégorie, année) sont lus dans `terme` ;
    `limite` et `decalage` ne découpent que la page renvoyée, pas le total.
    """
    qs = base(utilisateur, portee if portee in PORTEES else "tous")
    if etape in ETATS_VALIDES:
        qs = qs.filter(workflow__etat=etape)
    filtres, restants, resume = filtres_mod.extraire(terme) if terme else ({}, [], [])
    resultats, total = _executer(qs, filtres, restants)
    if total == 0 and filtres:
        # Les mots pris pour des filtres faisaient peut-être partie du titre : on réessaie en recherche libre.
        libres = [j for j in mots(terme) if j not in filtres_mod.OPERATEURS]
        essai, total_essai = _executer(qs, {}, libres)
        if total_essai:
            resultats, total, resume = essai, total_essai, ["recherche libre"]
    if etape in ETATS_VALIDES:
        resume = resume + [f"étape : {WorkflowInstance.Etat(etape).label}"]
    borne = limite or LIMITE_EXPORT
    page = resultats[decalage:decalage + borne]
    return (page if isinstance(page, list) else list(page)), total, resume


def selectionner(utilisateur, portee, terme="", limite=None, decalage=0, etape=None):
    """Retourne (documents, total). `limite` ne tronque que la liste renvoyée, pas le total."""
    documents, total, _ = selectionner_avec_filtres(utilisateur, portee, terme, limite, decalage, etape)
    return documents, total


def document_par_public_id(utilisateur, public_id):
    """Le document, s'il existe et si l'utilisateur a le droit de le consulter ; sinon None."""
    try:
        uuid.UUID(str(public_id))
    except ValueError:
        return None
    doc = Document.objects.select_related(*SELECT).filter(public_id=public_id).first()
    if doc is None or not policy.peut(utilisateur, Action.CONSULTER, doc):
        return None
    return doc


def publications(ids):
    """Dernière publication de chaque document : {document_id: Publication}."""
    etats = {}
    for p in Publication.objects.filter(document_id__in=ids).order_by(
        "document_id", "-date_publication", "-id"
    ):
        etats.setdefault(p.document_id, p)
    return etats


# --------------------------------------------------------------------------- #
# Présentation
# --------------------------------------------------------------------------- #

def formater(valeur):
    if valeur is None or valeur == "":
        return "—"
    if isinstance(valeur, bool):
        return "Oui" if valeur else "Non"
    if isinstance(valeur, datetime):
        return valeur.strftime("%d/%m/%Y")
    if isinstance(valeur, date):
        return valeur.strftime("%d/%m/%Y")
    return str(valeur)


def _code(doc):
    try:
        return code_document(doc) or ""
    except Exception:
        return ""


def _ligne_relation(libelle, autre, utilisateur, relation):
    if policy.peut(utilisateur, Action.CONSULTER, autre.document):
        texte = (
            f"{libelle} : {autre.type_texte.libelle} n° {autre.numero} "
            f"({autre.annee or '—'}) - {autre.titre_officiel}"
        )
    else:
        texte = f"{libelle} : (texte non accessible)"
    if relation.valide_par_id is None:
        texte += " [non validée]"
    return texte


def _relations(texte, utilisateur):
    lignes = []
    for r in texte.relations_sortantes.select_related(
        "type_relation", "texte_cible__type_texte", "texte_cible__document"
    ):
        lignes.append(_ligne_relation(r.type_relation.libelle, r.texte_cible, utilisateur, r))
    for r in texte.relations_entrantes.select_related(
        "type_relation__inverse", "texte_source__type_texte", "texte_source__document"
    ):
        inverse = r.type_relation.inverse
        libelle = inverse.libelle if inverse else f"inverse de « {r.type_relation.libelle} »"
        lignes.append(_ligne_relation(libelle, r.texte_source, utilisateur, r))
    return lignes


LIBELLES_INFOS = {
    "type_texte": "Type de texte",
    "numero": "Numéro",
    "annee": "Année",
    "titre_officiel": "Titre officiel",
    "objet": "Objet",
    "date_texte": "Date du texte",
    "date_publication": "Date de publication officielle",
    "date_entree_vigueur": "Entrée en vigueur",
    "autorite": "Autorité émettrice",
    "domaine": "Domaine",
    "langue": "Langue",
    "source": "Source",
    "reference_publication": "Référence de publication",
    "statut": "Statut juridique",
}
REFERENTIELS_INFOS = {
    "type_texte": TypeTexte,
    "autorite": Autorite,
    "domaine": Domaine,
    "langue": Langue,
    "statut": StatutJuridique,
}


def _champs_complementaires(infos):
    """Informations complémentaires d'un document non juridique : libellés français, référentiels résolus."""
    lignes = []
    for cle, valeur in infos.items():
        if cle == "code" or valeur in (None, ""):
            continue
        modele = REFERENTIELS_INFOS.get(cle)
        if modele is not None:
            try:
                valeur = modele.objects.filter(code=valeur).values_list("libelle", flat=True).first() or valeur
            except Exception:
                pass
        if isinstance(valeur, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", valeur):
            annee, mois, jour = valeur.split("-")
            valeur = f"{jour}/{mois}/{annee}"
        lignes.append((LIBELLES_INFOS.get(cle) or cle.replace("_", " ").capitalize(), valeur))
    return lignes


def fiche(doc, publication, utilisateur, detail=False):
    """Fiche d'un document : résumé (pour les tableaux), champs (pour les fiches) et relations."""
    t = getattr(doc, "texte_juridique", None)
    wf = getattr(doc, "workflow", None)
    etape = wf.get_etat_display() if wf else ""
    pub_libelle = ""
    if publication is not None:
        pub_libelle = ETATS_PUBLICATION.get(publication.etat, publication.etat)
        if publication.date_publication:
            pub_libelle += f" le {publication.date_publication.strftime('%d/%m/%Y')}"
        if publication.etat != "PUBLIE" and publication.motif_retrait:
            pub_libelle += f" (motif : {publication.motif_retrait})"
    statut = ""
    applicable = False
    if t is not None and t.statut is not None:
        applicable = bool(t.statut.est_applicable)
        statut = t.statut.libelle

    resume = {
        "public_id": str(doc.public_id),
        "titre": doc.titre,
        "nature": "Texte juridique" if doc.est_juridique else "Document non juridique",
        "code": _code(doc),
        "reference": doc.reference,
        "categorie": doc.categorie.libelle if doc.categorie else "",
        "service": str(doc.service),
        "etape": etape,
        "publication": ETATS_PUBLICATION.get(publication.etat, "") if publication else "",
        "date_publication": publication.date_publication if publication else None,
        "type": t.type_texte.libelle if t else "",
        "numero": t.numero if t else "",
        "annee": t.annee if t else None,
        "titre_officiel": t.titre_officiel if t else "",
        "statut": statut,
        "entree_vigueur": t.date_entree_vigueur if t else None,
    }

    champs = [
        ("Titre du document", doc.titre),
        ("Code", resume["code"]),
        ("Nature", resume["nature"]),
        ("Type de document", doc.type_document.libelle),
        ("Catégorie", resume["categorie"]),
        ("Service", resume["service"]),
        ("Référence", doc.reference),
        ("Date du document", doc.date_document),
        ("Niveau de confidentialité", doc.niveau_confidentialite.libelle),
        ("Étape du circuit", etape),
        ("Publication", pub_libelle),
    ]
    if doc.version_courante is not None:
        v = doc.version_courante
        champs.append(("Version courante", f"v{v.numero} - {v.get_statut_display()} - {v.nom_original}"))
    if t is not None:
        champs += [
            ("Type de texte", t.type_texte.libelle),
            ("Numéro", t.numero),
            ("Année", t.annee),
            ("Titre officiel", t.titre_officiel),
            ("Objet", t.objet),
            ("Date du texte", t.date_texte),
            ("Date de publication officielle", t.date_publication),
            ("Entrée en vigueur", t.date_entree_vigueur),
            ("Autorité émettrice", t.autorite.libelle if t.autorite else ""),
            ("Domaine", t.domaine.libelle if t.domaine else ""),
            ("Langue", t.langue.libelle if t.langue else ""),
            ("Source", t.source),
            ("Référence de publication", t.reference_publication),
            ("Statut juridique", statut + (" (applicable)" if applicable else "")),
            ("Dernière vérification", t.date_derniere_verification),
        ]
    else:
        infos = (doc.metadonnees_ext or {}).get("informations_complementaires")
        if isinstance(infos, dict):
            champs += _champs_complementaires(infos)

    champs = [(libelle, formater(valeur)) for libelle, valeur in champs]
    relations = _relations(t, utilisateur) if (detail and t is not None) else []
    return {"titre": doc.titre, "resume": resume, "champs": champs, "relations": relations}


def tableau(colonnes, resumes):
    """Tableau Markdown. colonnes : [(titre, clé)]."""
    def cellule(valeur):
        return formater(valeur).replace("|", "/").replace("\n", " ").strip()

    lignes = [
        "| " + " | ".join(titre for titre, _ in colonnes) + " |",
        "|" + "|".join("---" for _ in colonnes) + "|",
    ]
    for r in resumes:
        lignes.append("| " + " | ".join(cellule(r.get(cle)) for _, cle in colonnes) + " |")
    return "\n".join(lignes)