"""Notifications déclenchées par le circuit de validation (cahier des charges §29).

Règles : l'auteur de l'action n'est jamais notifié ; chaque destinataire doit avoir le droit de
consulter le document (aucun avis sur un texte qu'il ne peut pas voir) ; une erreur de
notification ne bloque jamais l'action métier.
"""

import logging

from django.contrib.auth import get_user_model
from django.db import transaction

from apps.accounts import policy, roles
from apps.accounts.policy import Action
from apps.juridique.models import TexteJuridique

from . import services
from .models import Notification

logger = logging.getLogger(__name__)

T = Notification.Type
JURIDIQUES = frozenset({roles.AGENT_JURIDIQUE, roles.RESPONSABLE_JURIDIQUE})
RESPONSABLES = frozenset({roles.RESPONSABLE_JURIDIQUE})

# code de l'action -> (type, message, groupe de destinataires)
REGLES = {
    "soumettre": (T.DOCUMENT_A_VALIDER, "{acteur} a envoyé « {titre} » en vérification juridique.", "juridiques"),
    "verifier": (
        T.DOCUMENT_A_VALIDER,
        "{acteur} a terminé la vérification de « {titre} » : le texte attend votre validation.",
        "responsables",
    ),
    "retourner": (T.DOCUMENT_REJETE, "{acteur} a retourné « {titre} » pour correction.{motif}", "parties"),
    "publier": (T.DOCUMENT_PUBLIE, "{acteur} a publié « {titre} » sur le portail public.", "parties"),
    "lever": (T.DOCUMENT_PUBLIE, "{acteur} a levé la suspension de « {titre} ».", "parties"),
    "suspendre": (
        T.DOCUMENT_RETIRE,
        "{acteur} a suspendu la publication de « {titre} ».{motif}",
        "parties_et_juridiques",
    ),
    "retirer": (
        T.DOCUMENT_RETIRE,
        "{acteur} a retiré « {titre} » de la publication.{motif}",
        "parties_et_juridiques",
    ),
}


def _par_roles(roles_vises):
    modele = get_user_model()
    return list(modele.objects.filter(is_active=True, groups__name__in=list(roles_vises)).distinct())


def _parties(document, texte):
    candidats = [document.proprietaire]
    if texte is not None:
        candidats += [texte.cree_par, texte.verifie_par]
    return [c for c in candidats if c is not None]


def _candidats(groupe, document, texte):
    if groupe == "juridiques":
        return _par_roles(JURIDIQUES)
    if groupe == "responsables":
        return _par_roles(RESPONSABLES)
    if groupe == "parties":
        return _parties(document, texte)
    return _parties(document, texte) + _par_roles(JURIDIQUES)


def _autorises(candidats, acteur, document):
    vus, retenus = set(), []
    for utilisateur in candidats:
        if utilisateur.pk in vus or utilisateur.pk == acteur.pk:
            continue
        vus.add(utilisateur.pk)
        if policy.peut(utilisateur, Action.CONSULTER, document):
            retenus.append(utilisateur)
    return retenus


def _programmer_email(notification):
    transaction.on_commit(lambda: services.envoyer_email(notification))


def _declencher(code, document, acteur, commentaire):
    if code == "soumettre" and not document.est_juridique:
        regle = (
            T.DOCUMENT_A_VALIDER,
            "{acteur} a transmis « {titre} » au responsable juridique pour validation.",
            "responsables",
        )
    else:
        regle = REGLES.get(code)
    if regle is None:
        return []
    type_notification, modele, groupe = regle
    texte = TexteJuridique.objects.filter(document=document).first()
    message = modele.format(
        acteur=acteur.get_full_name() or acteur.get_username(),
        titre=document.titre,
        motif=f" Motif : {commentaire}" if commentaire else "",
    )
    crees = []
    for destinataire in _autorises(_candidats(groupe, document, texte), acteur, document):
        notification = services.notifier(destinataire, type_notification, message, objet=document)
        _programmer_email(notification)
        crees.append(notification)
    return crees

def declencher(code, document, acteur, commentaire=""):
    """Crée les notifications d'une action du circuit. Ne lève jamais d'exception."""
    try:
        with transaction.atomic():
            return _declencher(code, document, acteur, (commentaire or "").strip())
    except Exception:  # noqa: BLE001
        logger.exception("Notifications non créées pour l'action %s", code)
        return []

def declencher_suppression(document, acteur, commentaire=""):
    """
    Notifie les parties autorisées lors d'une suppression définitive.

    À appeler avant la suppression du document et dans sa transaction.
    La notification ne conserve volontairement aucun lien vers le document.
    Une absence de destinataire autorisé bloque la purge.
    """
    texte = TexteJuridique.objects.filter(document=document).first()
    nom_acteur = acteur.get_full_name() or acteur.get_username()

    if document.est_juridique:
        if texte is None:
            raise ValueError(
                "La fiche juridique est absente : notification de suppression refusée."
            )
        titre = texte.titre_officiel
        message = (
            f"{nom_acteur} a supprimé définitivement l'article juridique "
            f"« {titre} »."
        )
    else:
        if texte is not None:
            raise ValueError(
                "Un document non juridique ne peut pas avoir de fiche juridique associée."
            )
        message = (
            f"{nom_acteur} a supprimé définitivement le document "
            f"« {document.titre} »."
        )

    if roles.RESPONSABLE_JURIDIQUE not in roles.roles_de(acteur):
        raise PermissionError(
            "Seul le Responsable Juridique peut déclencher une notification de suppression."
        )
    motif = (commentaire or "").strip()
    if motif:
        message += f" Motif : {motif}"

    candidats = _candidats("parties_et_juridiques", document, texte)
    destinataires = _autorises(candidats, acteur, document)

    if not destinataires:
        raise ValueError(
            "Aucun destinataire autorisé ne peut recevoir la notification de suppression."
        )

    crees = []

    for destinataire in destinataires:
        # objet=None : aucun lien vers le document supprimé ne sera enregistré.
        notification = services.notifier(
            destinataire,
            T.DOCUMENT_SUPPRIME,
            message,
        )
        _programmer_email(notification)
        crees.append(notification)

    return crees