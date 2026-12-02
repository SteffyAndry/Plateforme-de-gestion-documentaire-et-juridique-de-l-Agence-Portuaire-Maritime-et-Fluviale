"""Politique d'accès : la matrice des droits du cahier des charges (§6, §14, §40).

Toutes les décisions sont prises côté serveur, à partir de la base de données :
connaître l'URL d'un document ne donne jamais accès à ce document.

Fonctions publiques :
    peut(utilisateur, action, document)  -> bool
    queryset_visible(utilisateur)        -> QuerySet de Document (consultation interne)
    documents_publics()                  -> QuerySet de Document (portail public)
    niveau_acces(utilisateur, document)  -> int (0 = aucun accès)
"""

from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.accounts import roles
from apps.accounts.models import Service
from apps.ged.models import Document, DroitAcces
from apps.publication.models import Publication
from apps.workflow.models import WorkflowInstance

# Rangs des niveaux de confidentialité (référentiel NiveauConfidentialite.rang).
RANG_PUBLIC = 1
RANG_INTERNE = 2
RANG_CONFIDENTIEL = 3

# Niveaux d'accès, du plus faible au plus fort. Chaque niveau inclut les précédents.
AUCUN = 0
LECTURE = 1
TELECHARGEMENT = 2
ECRITURE = 3
GESTION = 4

_ORDRE_DROITS = {
    DroitAcces.Droit.LECTURE: LECTURE,
    DroitAcces.Droit.TELECHARGEMENT: TELECHARGEMENT,
    DroitAcces.Droit.ECRITURE: ECRITURE,
    DroitAcces.Droit.GESTION: GESTION,
}

# Seuls ces rôles donnent accès au contenu. Les administrateurs n'y ont pas accès
# automatiquement (cahier des charges §6.1).
ROLES_CONTENU = frozenset(
    {roles.AGENT_APMF, roles.AGENT_JURIDIQUE, roles.RESPONSABLE_JURIDIQUE}
)
ROLES_JURIDIQUES = frozenset({roles.AGENT_JURIDIQUE, roles.RESPONSABLE_JURIDIQUE})

# Un document juridique n'est modifiable que dans ces états du workflow.
ETATS_MODIFIABLES = frozenset(
    {
        WorkflowInstance.Etat.BROUILLON,
        WorkflowInstance.Etat.PREPARATION,
        WorkflowInstance.Etat.RETOUR_CORRECTION,
    }
)


class Action(models.TextChoices):
    CONSULTER = "CONSULTER", "Consulter"
    TELECHARGER = "TELECHARGER", "Télécharger"
    MODIFIER = "MODIFIER", "Modifier"
    VALIDER = "VALIDER", "Valider"
    PUBLIER = "PUBLIER", "Publier"
    RETIRER_PUBLICATION = "RETIRER_PUBLICATION", "Retirer ou suspendre la publication"
    GERER_DROITS = "GERER_DROITS", "Gérer les droits d'accès"


# --------------------------------------------------------------------------- #
# Outils internes
# --------------------------------------------------------------------------- #

def _roles_contenu(utilisateur):
    return roles.roles_de(utilisateur) & ROLES_CONTENU


def _services_visibles(utilisateur):
    """Service de l'utilisateur et tous ses sous-services."""
    if getattr(utilisateur, "service_id", None) is None:
        return set()
    ids = {utilisateur.service_id}
    frontiere = {utilisateur.service_id}
    while frontiere:
        enfants = set(
            Service.objects.filter(parent_id__in=frontiere).values_list("id", flat=True)
        ) - ids
        ids |= enfants
        frontiere = enfants
    return ids


def _droits_valides(utilisateur):
    """Droits explicites non expirés, donnés à l'utilisateur ou à l'un de ses groupes."""
    return DroitAcces.objects.filter(
        Q(utilisateur=utilisateur) | Q(groupe__in=utilisateur.groups.all())
    ).filter(Q(date_expiration__isnull=True) | Q(date_expiration__gt=timezone.now()))


def _est_publie(document):
    return Publication.objects.filter(
        document=document, etat=Publication.Etat.PUBLIE
    ).exists()


def _etat_workflow(document):
    instance = getattr(document, "workflow", None)
    return instance.etat if instance else None


def _niveau_par_confidentialite(utilisateur, document):
    rang = document.niveau_confidentialite.rang
    if rang <= RANG_INTERNE:
        if not document.est_juridique or _est_publie(document):
            return TELECHARGEMENT
        return AUCUN
    if rang == RANG_CONFIDENTIEL and document.service_id in _services_visibles(utilisateur):
        return TELECHARGEMENT
    return AUCUN


def _niveau_explicite(utilisateur, document):
    chemin = document.dossier.chemin if document.dossier_id else ""
    niveau = AUCUN
    droits = (
        _droits_valides(utilisateur)
        .filter(Q(document=document) | Q(dossier__isnull=False, herite=True))
        .select_related("dossier")
    )
    for droit in droits:
        if droit.document_id is None:
            if not chemin or not chemin.startswith(droit.dossier.chemin):
                continue
        niveau = max(niveau, _ORDRE_DROITS[droit.droit])
    return niveau


# --------------------------------------------------------------------------- #
# API publique
# --------------------------------------------------------------------------- #

def niveau_acces(utilisateur, document):
    """Niveau d'accès (0 à 4) de l'utilisateur sur le document."""
    if document.etat_cycle == Document.EtatCycle.SUPPRIME_LOGIQUE:
        return AUCUN
    roles_utilisateur = _roles_contenu(utilisateur)
    if not roles_utilisateur:
        return AUCUN

    niveau = _niveau_par_confidentialite(utilisateur, document)
    niveau = max(niveau, _niveau_explicite(utilisateur, document))
    if document.proprietaire_id == utilisateur.pk:
        niveau = max(niveau, ECRITURE)
    if document.est_juridique and roles_utilisateur & ROLES_JURIDIQUES:
        niveau = max(niveau, ECRITURE)

    # Exception étroite : le responsable consulte/télécharge un document GED
    # standard d'un autre service uniquement lorsqu'il attend sa validation.
    if (
        roles.RESPONSABLE_JURIDIQUE in roles_utilisateur
        and not document.est_juridique
        and document.etat_cycle == Document.EtatCycle.ACTIF
        and _etat_workflow(document) == WorkflowInstance.Etat.VALIDATION
    ):
        niveau = max(niveau, TELECHARGEMENT)
    return niveau

def peut(utilisateur, action, document):
    """Décide si l'utilisateur peut effectuer l'action sur le document."""
    action = Action(action)
    niveau = niveau_acces(utilisateur, document)
    if niveau == AUCUN:
        return False

    est_responsable = roles.RESPONSABLE_JURIDIQUE in roles.roles_de(utilisateur)
    juridique = document.est_juridique
    etat = _etat_workflow(document)

    if action == Action.CONSULTER:
        return True

    if action == Action.TELECHARGER:
        return niveau >= TELECHARGEMENT

    if action == Action.MODIFIER:
        if document.etat_cycle != Document.EtatCycle.ACTIF or niveau < ECRITURE:
            return False
        # Le propriétaire conserve la lecture, mais l'écriture est verrouillée
        # dès que le document quitte les états modifiables, y compris en GED standard.
        return etat is None or etat in ETATS_MODIFIABLES

    if action == Action.VALIDER:
        return (
            est_responsable
            and document.etat_cycle == Document.EtatCycle.ACTIF
            and etat == WorkflowInstance.Etat.VALIDATION
        )

    if action == Action.PUBLIER:
        version = document.version_courante
        return (
            est_responsable
            and document.etat_cycle == Document.EtatCycle.ACTIF
            and etat == WorkflowInstance.Etat.VALIDATION
            and version is not None
            and version.statut == "VALIDEE"
        )

    if action == Action.RETIRER_PUBLICATION:
        return (
            est_responsable
            and Publication.objects.filter(
                document=document,
                etat__in=[Publication.Etat.PUBLIE, Publication.Etat.SUSPENDU],
            ).exists()
        )

    if action == Action.GERER_DROITS:
        return niveau >= GESTION or (est_responsable and juridique)

    return False

def queryset_visible(utilisateur):
    """Documents que l'utilisateur peut consulter (même logique que niveau_acces >= LECTURE)."""
    roles_utilisateur = _roles_contenu(utilisateur)
    if not roles_utilisateur:
        return Document.objects.none()

    conditions = Q(proprietaire=utilisateur)
    if roles_utilisateur & ROLES_JURIDIQUES:
        conditions |= Q(est_juridique=True)

    droits = _droits_valides(utilisateur)
    conditions |= Q(pk__in=droits.filter(document__isnull=False).values("document_id"))
    for chemin in droits.filter(dossier__isnull=False, herite=True).values_list(
        "dossier__chemin", flat=True
    ):
        if chemin:
            conditions |= Q(dossier__chemin__startswith=chemin)

    publies = Publication.objects.filter(etat=Publication.Etat.PUBLIE).values("document_id")
    conditions |= Q(niveau_confidentialite__rang__lte=RANG_INTERNE) & (
        Q(est_juridique=False) | Q(pk__in=publies)
    )
    services = _services_visibles(utilisateur)
    if services:
        conditions |= Q(
            niveau_confidentialite__rang=RANG_CONFIDENTIEL, service_id__in=services
        )

    # Même exception que niveau_acces : pas d'accès anticipé aux documents
    # standards des autres services hors de la file de validation.
    if roles.RESPONSABLE_JURIDIQUE in roles_utilisateur:
        conditions |= Q(
            est_juridique=False,
            etat_cycle=Document.EtatCycle.ACTIF,
            workflow__etat=WorkflowInstance.Etat.VALIDATION,
        )

    return Document.objects.filter(conditions).exclude(
        etat_cycle=Document.EtatCycle.SUPPRIME_LOGIQUE
    )

def documents_publics():
    """Documents visibles sur le portail public (sans compte).

    Conditions cumulées : publication active (PUBLIE), document actif, niveau Public,
    et pour un texte juridique un statut qui autorise la publication.
    """
    return Document.objects.filter(
        etat_cycle=Document.EtatCycle.ACTIF,
        niveau_confidentialite__rang=RANG_PUBLIC,
        pk__in=Publication.objects.filter(etat=Publication.Etat.PUBLIE).values("document_id"),
    ).filter(
        Q(est_juridique=False)
        | Q(texte_juridique__statut__autorise_publication=True)
    )


def services_accessibles(utilisateur):
    """Identifiants du service de l'utilisateur et de ses sous-services (vide si aucun service)."""
    return _services_visibles(utilisateur)
