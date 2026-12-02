"""Indicateurs des tableaux de bord internes (cahier des charges §30).

Chaque section n'est calculée que pour les rôles autorisés. Les chiffres du tableau GED partent
de queryset_visible : un agent ne compte jamais un document hors de son périmètre.
"""

import shutil
from datetime import timedelta

from django.db import connection
from django.db.models import Count, Q
from django.utils import timezone

from apps.accounts import policy, roles
from apps.accounts.policy import queryset_visible, services_accessibles
from apps.ged import fichiers
from apps.ged.models import Document, Dossier
from apps.indexation.models import TraitementFichier
from apps.juridique.models import TexteJuridique
from apps.recherche import api_navigation as navigation_publique
from apps.recherche import services as recherche_services

ROLES_JURIDIQUE = {roles.AGENT_JURIDIQUE, roles.RESPONSABLE_JURIDIQUE, roles.ADMIN_APPLICATIF}
ROLES_GED = {roles.AGENT_APMF, roles.AGENT_JURIDIQUE, roles.RESPONSABLE_JURIDIQUE}
ROLES_TECHNIQUE = {roles.ADMIN_SYSTEME}
LIMITE_LISTE = 5
HORIZON_ECHEANCE_JOURS = 90


# JDOC_PORTAIL_PUBLIC_STATS_V1
def portail_public():
    """Indicateurs identiques à ceux affichés sur l'accueil public."""
    documents = policy.documents_publics()

    textes_en_vigueur = recherche_services.rechercher(
        documents,
        {"statut": "en_vigueur"},
        public=True,
    ).count()

    arbre_categories = navigation_publique._arbre()

    def compter_categories(noeuds):
        return sum(
            1 + compter_categories(noeud["enfants"])
            for noeud in noeuds
        )

    return {
        "documents_publies": documents.count(),
        "textes_en_vigueur": textes_en_vigueur,
        "categories": compter_categories(arbre_categories),
    }


def _ligne_texte(texte, date):
    return {
        "public_id": str(texte.document.public_id),
        "titre": texte.titre_officiel,
        "statut": {"code": texte.statut.code, "libelle": texte.statut.libelle},
        "date": date,
    }


def juridique():
    textes = TexteJuridique.objects.exclude(
        document__etat_cycle=Document.EtatCycle.SUPPRIME_LOGIQUE
    )
    lignes = (
        textes.order_by()
        .values("statut__code", "statut__libelle", "statut__ordre")
        .annotate(nombre=Count("pk"))
        .order_by("statut__ordre", "statut__libelle")
    )
    par_statut = [
        {"code": l["statut__code"], "libelle": l["statut__libelle"], "nombre": l["nombre"]}
        for l in lignes
    ]
    comptes = {l["code"]: l["nombre"] for l in par_statut}

    instance = getattr(policy, "WorkflowInstance", None)
    # JDOC_COMPTE_VALIDATION_RATTACHE_V1
    # Les workflows détachés après purge restent dans l'historique,
    # mais ne représentent plus des documents en attente.
    en_attente = (
        instance.objects.filter(
            definition=instance.Definition.JURIDIQUE,
            etat=instance.Etat.VALIDATION,
            document__isnull=False,
            document__est_juridique=True,
            document__etat_cycle=Document.EtatCycle.ACTIF,
        ).count()
        if instance
        else None
    )

    base = textes.select_related("document", "statut")
    return {
        "total": sum(comptes.values()),
        "en_vigueur": comptes.get("en_vigueur", 0),
        "abroges": comptes.get("abroge", 0),
        "a_verifier": comptes.get("a_verifier", 0) + comptes.get("non_verifie", 0),
        "en_attente_validation": en_attente,
        "par_statut": par_statut,
        "recents": [
            _ligne_texte(t, t.created_at) for t in base.order_by("-created_at", "-pk")[:LIMITE_LISTE]
        ],
        "modifies": [
            _ligne_texte(t, t.updated_at) for t in base.order_by("-updated_at", "-pk")[:LIMITE_LISTE]
        ],
    }


def ged(utilisateur):
    visibles = queryset_visible(utilisateur)
    aujourdhui = timezone.localdate()
    par_service = (
        visibles.order_by()
        .values("service__libelle")
        .annotate(nombre=Count("pk"))
        .order_by("-nombre", "service__libelle")[:8]
    )
    recents = visibles.select_related("type_document", "niveau_confidentialite").order_by(
        "-date_integration", "-pk"
    )[:LIMITE_LISTE]
    dossiers = (
        Dossier.objects.filter(etat=Dossier.Etat.ACTIF)
        .filter(Q(proprietaire=utilisateur) | Q(service_id__in=services_accessibles(utilisateur)))
        .count()
    )
    echeances = visibles.filter(
        conservation_jusqua__gte=aujourdhui,
        conservation_jusqua__lte=aujourdhui + timedelta(days=HORIZON_ECHEANCE_JOURS),
    ).count()
    return {
        "documents": visibles.count(),
        "dossiers": dossiers,
        "echeances": echeances,
        "par_service": [
            {"service": l["service__libelle"] or "Sans service", "nombre": l["nombre"]}
            for l in par_service
        ],
        "recents": [
            {
                "public_id": str(d.public_id),
                "titre": d.titre,
                "type": d.type_document.libelle,
                "niveau": d.niveau_confidentialite.libelle,
                "date": d.date_integration,
            }
            for d in recents
        ],
    }


def _file(type_traitement):
    statuts = TraitementFichier.Statut
    comptes = dict(
        TraitementFichier.objects.filter(type=type_traitement)
        .order_by()
        .values_list("statut")
        .annotate(n=Count("pk"))
    )
    return {
        "en_attente": comptes.get(statuts.EN_ATTENTE, 0),
        "en_cours": comptes.get(statuts.EN_COURS, 0),
        "echec": comptes.get(statuts.ECHEC, 0),
    }


def _disque():
    try:
        usage = shutil.disk_usage(fichiers._racine())
    except Exception:  # noqa: BLE001 - un disque illisible ne doit pas casser le tableau
        return None
    return {"total": usage.total, "libre": usage.free}


def _base_de_donnees():
    try:
        connection.ensure_connection()
    except Exception:  # noqa: BLE001
        return "indisponible"
    return "ok"


def technique():
    return {
        "indexation": _file(TraitementFichier.Type.INDEXATION),
        "ocr": _file(TraitementFichier.Type.OCR),
        "disque": _disque(),
        "base_de_donnees": _base_de_donnees(),
    }
