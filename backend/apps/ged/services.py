"""Dépôt de documents et de versions : droits, stockage, base de données et audit.

Les contrôles de fichier et le stockage se font avant la transaction : si le fichier est
refusé, l'échec est tout de même journalisé. Si l'enregistrement en base échoue, le fichier
stocké est supprimé (aucun fichier orphelin). L'indexation est planifiée dans la transaction
et exécutée plus tard par le worker (python manage.py traiter_fichiers).
"""

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max

from apps.accounts import roles
from apps.accounts.controle import exiger_acces
from apps.accounts.policy import ROLES_CONTENU, ROLES_JURIDIQUES, Action
from apps.audit.models import AuditLog
from apps.audit.services import journaliser
from apps.indexation import traitement

from . import fichiers
from .models import Document, Version


def _acteur(utilisateur):
    return utilisateur if getattr(utilisateur, "is_authenticated", False) else None


def verifier_depot(utilisateur, est_juridique, request=None):
    """Droit de déposer un nouveau document. Un texte juridique exige un rôle juridique."""
    autorises = ROLES_JURIDIQUES if est_juridique else ROLES_CONTENU
    if roles.roles_de(utilisateur) & autorises:
        return
    journaliser(
        AuditLog.Action.REFUS_ACCES,
        utilisateur=_acteur(utilisateur),
        objet_type="ged.document",
        request=request,
        resultat=AuditLog.Resultat.REFUS,
        nouvelle_valeur={"action_demandee": "DEPOSER", "est_juridique": est_juridique},
    )
    raise PermissionDenied("Dépôt non autorisé.")


def _recevoir(fichier, auteur, request, document=None):
    try:
        return fichiers.recevoir(fichier)
    except fichiers.FichierRefuse as erreur:
        journaliser(
            AuditLog.Action.DEPOT,
            utilisateur=_acteur(auteur),
            objet=document,
            objet_type="ged.document",
            request=request,
            resultat=AuditLog.Resultat.ECHEC,
            nouvelle_valeur={
                "nom": str(getattr(fichier, "name", ""))[:255],
                "raison": str(erreur),
            },
        )
        raise


def _creer_version(document, stocke, auteur, motif, est_original):
    dernier = document.versions.aggregate(maximum=Max("numero"))["maximum"] or 0
    return Version.objects.create(
        document=document,
        numero=dernier + 1,
        fichier_chemin=stocke.chemin,
        nom_original=stocke.nom_original,
        mime=stocke.mime,
        taille_octets=stocke.taille,
        sha256=stocke.sha256,
        auteur=auteur,
        motif=motif,
        est_original=est_original,
    )


def _evenement_depot(document, version, auteur, request):
    journaliser(
        AuditLog.Action.DEPOT,
        utilisateur=auteur,
        objet=document,
        request=request,
        nouvelle_valeur={
            "version": version.numero,
            "nom": version.nom_original,
            "mime": version.mime,
            "taille": version.taille_octets,
            "sha256": version.sha256,
        },
    )


def deposer_document(*, auteur, fichier, champs, motif="Dépôt initial", request=None):
    """Crée un document et sa première version (l'original). Renvoie la Version.

    `champs` : champs du Document (titre, type_document, service, niveau_confidentialite
    obligatoires ; est_juridique, dossier, categorie, langue, description, etc.).
    Le propriétaire est toujours l'auteur du dépôt.
    """
    champs = dict(champs)
    champs.pop("proprietaire", None)
    verifier_depot(auteur, bool(champs.get("est_juridique")), request=request)
    stocke = _recevoir(fichier, auteur, request)
    try:
        with transaction.atomic():
            document = Document.objects.create(proprietaire=auteur, **champs)
            version = _creer_version(document, stocke, auteur, motif, est_original=True)
            document.version_courante = version
            document.save(update_fields=["version_courante", "updated_at"])
            journaliser(
                AuditLog.Action.CREATION,
                utilisateur=auteur,
                objet=document,
                request=request,
                nouvelle_valeur={"titre": document.titre},
            )
            _evenement_depot(document, version, auteur, request)
            traitement.planifier_indexation(version)
    except Exception:
        fichiers.supprimer(stocke.chemin)
        raise
    return version


def ajouter_version(*, document, fichier, auteur, motif="", request=None):
    """Ajoute une version à un document existant. Exige le droit de modification."""
    exiger_acces(auteur, Action.MODIFIER, document, request=request)
    stocke = _recevoir(fichier, auteur, request, document=document)
    try:
        with transaction.atomic():
            verrouille = Document.objects.select_for_update().get(pk=document.pk)
            version = _creer_version(verrouille, stocke, auteur, motif, est_original=False)
            # Un texte juridique garde sa version validée jusqu'à la validation de la nouvelle.
            if not verrouille.est_juridique or verrouille.version_courante_id is None:
                verrouille.version_courante = version
                verrouille.save(update_fields=["version_courante", "updated_at"])
            _evenement_depot(verrouille, version, auteur, request)
            traitement.planifier_indexation(version)
    except Exception:
        fichiers.supprimer(stocke.chemin)
        raise
    return version
