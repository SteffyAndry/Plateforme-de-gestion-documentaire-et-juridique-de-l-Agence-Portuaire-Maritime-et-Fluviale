"""Administration des utilisateurs (cahier des charges §21, §22, §47).

Principes : l'administrateur ne connaît jamais un mot de passe (lien à usage unique envoyé à
l'agent) ; les comptes administrateur système et superutilisateur ne sont pas gérables ici ;
personne ne modifie ses propres rôles, son service, son expiration ni ne se désactive ;
chaque changement est journalisé avec l'ancienne et la nouvelle valeur.
"""

import logging
import uuid
from datetime import datetime, time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from apps.audit.models import AuditLog
from apps.audit.services import journaliser

from . import roles
from .models import AppareilTOTP, CodeSecours
from .verrouillage import est_verrouille

logger = logging.getLogger(__name__)
Utilisateur = get_user_model()

OBJET = "accounts.utilisateur"
ROLES_ATTRIBUABLES = (
    roles.AGENT_APMF,
    roles.AGENT_JURIDIQUE,
    roles.RESPONSABLE_JURIDIQUE,
    roles.ADMIN_APPLICATIF,
)
CHAMPS_SIMPLES = ("email", "first_name", "last_name", "matricule")


class ErreurAdministration(Exception):
    """Opération impossible (message destiné à l'administrateur)."""


def exiger_administrateur(acteur, request=None):
    if roles.ADMIN_APPLICATIF not in roles.roles_de(acteur):
        journaliser(
            AuditLog.Action.REFUS_ACCES,
            utilisateur=acteur,
            objet_type=OBJET,
            request=request,
            resultat=AuditLog.Resultat.REFUS,
            nouvelle_valeur={"action_demandee": "ADMINISTRER_UTILISATEURS"},
        )
        raise PermissionDenied("Accès refusé.")


def est_gerable(cible):
    return (
        getattr(cible, "supprime_le", None) is None
        and not cible.is_superuser
        and not cible.groups.filter(name=roles.ADMIN_SYSTEME).exists()
    )


def _verifier_gerable(cible):
    if getattr(cible, "supprime_le", None) is not None:
        raise ErreurAdministration("Ce compte a déjà été supprimé.")

    if not est_gerable(cible):
        raise ErreurAdministration(
            "Ce compte (administrateur système ou superutilisateur) n'est pas gérable depuis l'application."
        )


def roles_du_compte(cible):
    return {g.name for g in cible.groups.all() if g.name in roles.ROLES}


def _jour(date_expiration):
    if date_expiration is None:
        return None
    return timezone.localtime(date_expiration).date().isoformat()


def _fin_de_journee(jour):
    if jour is None:
        return None
    return timezone.make_aware(datetime.combine(jour, time(23, 59, 59)))


def representer(cible, acteur):
    return {
        "id": cible.pk,
        "username": cible.username,
        "nom": cible.get_full_name(),
        "first_name": cible.first_name,
        "last_name": cible.last_name,
        "email": cible.email,
        "matricule": cible.matricule,
        "photo_url": f"/api/auth/photo/{cible.pk}/" if cible.photo_profil else None,
        "service": (
            {"code": cible.service.code, "libelle": cible.service.libelle} if cible.service_id else None
        ),
        "roles": sorted(roles_du_compte(cible)),
        "is_active": cible.is_active,
        "est_expire": cible.est_expire(),
        "date_expiration": _jour(cible.date_expiration),
        "verrouille": est_verrouille(cible.username),
        "mdp_defini": cible.has_usable_password(),
        "last_login": cible.last_login,
        "date_joined": cible.date_joined,
        "gerable": est_gerable(cible),
        "est_moi": cible.pk == acteur.pk,
    }


# --------------------------------------------------------------------------- #
# Lien de définition du mot de passe
# --------------------------------------------------------------------------- #
def lien_definition(utilisateur):
    uid = urlsafe_base64_encode(force_bytes(utilisateur.pk))
    token = default_token_generator.make_token(utilisateur)
    return f"{settings.SITE_URL.rstrip('/')}/mot-de-passe/{uid}/{token}"


def _envoyer_email_lien(utilisateur, lien, creation):
    jours = max(1, getattr(settings, "PASSWORD_RESET_TIMEOUT", 259200) // 86400)
    prenom = utilisateur.first_name or utilisateur.get_username()
    if creation:
        sujet = "[JDoc APMF] Votre compte est créé"
        introduction = (
            f"Un compte JDoc APMF a été créé pour vous. Votre identifiant est : {utilisateur.get_username()}."
        )
    else:
        sujet = "[JDoc APMF] Réinitialisation de votre mot de passe"
        introduction = "Un administrateur a demandé la réinitialisation de votre mot de passe."
    corps = (
        f"Bonjour {prenom},\n\n{introduction}\n\n"
        f"Définissez votre mot de passe en suivant ce lien (valable {jours} jour{'s' if jours > 1 else ''}, "
        f"utilisable une seule fois) :\n{lien}\n\n"
        "Si vous n'êtes pas à l'origine de cette demande, ignorez ce message.\n\n"
        "-- \nMessage automatique de JDoc APMF."
    )
    try:
        send_mail(sujet, corps, settings.DEFAULT_FROM_EMAIL, [utilisateur.email], fail_silently=False)
    except Exception:  # noqa: BLE001 - un e-mail en échec ne doit pas annuler l'opération
        logger.exception("E-mail du lien de définition non envoyé (utilisateur %s)", utilisateur.pk)
        return False
    return True


def _programmer_email(utilisateur, lien, creation):
    transaction.on_commit(lambda: _envoyer_email_lien(utilisateur, lien, creation))


def utilisateur_du_lien(uid, token):
    """L'utilisateur désigné par un lien valide, sinon None (aucune précision sur la cause)."""
    try:
        utilisateur = Utilisateur.objects.get(pk=force_str(urlsafe_base64_decode(uid)))
    except (TypeError, ValueError, OverflowError, Utilisateur.DoesNotExist):
        return None
    if not utilisateur.is_active or utilisateur.est_expire():
        return None
    if not default_token_generator.check_token(utilisateur, token):
        return None
    return utilisateur


def definir_mot_de_passe(uid, token, nouveau, request=None):
    """Définit le mot de passe via un lien. Lève ValidationError si la politique n'est pas respectée."""
    utilisateur = utilisateur_du_lien(uid, token)
    if utilisateur is None:
        raise ErreurAdministration("Lien invalide ou expiré.")

    if (
        utilisateur.mot_de_passe_secondaire
        and check_password(nouveau, utilisateur.mot_de_passe_secondaire)
    ):
        raise ValidationError(
            "Le mot de passe principal doit être différent du mot de passe secondaire."
        )

    validate_password(nouveau, utilisateur)
    with transaction.atomic():
        utilisateur.set_password(nouveau)
        utilisateur.mdp_change_le = timezone.now()
        utilisateur.save(update_fields=["password", "mdp_change_le"])
        journaliser(
            AuditLog.Action.MODIFICATION,
            utilisateur=utilisateur,
            objet=utilisateur,
            request=request,
            nouvelle_valeur={"mot_de_passe_defini": True},
        )
    return utilisateur


# --------------------------------------------------------------------------- #
# Actions de l'administrateur
# --------------------------------------------------------------------------- #
def creer(acteur, donnees, codes_roles, request=None):
    """Crée un compte sans mot de passe et envoie le lien d'activation. Renvoie (utilisateur, lien)."""
    codes = sorted(set(codes_roles))
    if not set(codes) <= set(ROLES_ATTRIBUABLES):
        raise ErreurAdministration("Rôle non attribuable depuis l'application.")
    with transaction.atomic():
        utilisateur = Utilisateur(
            username=donnees["username"],
            email=donnees["email"],
            first_name=donnees.get("first_name", ""),
            last_name=donnees.get("last_name", ""),
            matricule=donnees.get("matricule", ""),
            service=donnees.get("service"),
            date_expiration=_fin_de_journee(donnees.get("date_expiration")),
        )
        utilisateur.set_unusable_password()
        utilisateur.save()
        for code in codes:
            roles.attribuer_role(utilisateur, code)
        journaliser(
            AuditLog.Action.CREATION,
            utilisateur=acteur,
            objet=utilisateur,
            request=request,
            nouvelle_valeur={
                "username": utilisateur.username,
                "email": utilisateur.email,
                "service": utilisateur.service.code if utilisateur.service_id else None,
                "roles": codes,
                "date_expiration": _jour(utilisateur.date_expiration),
            },
        )
        lien = lien_definition(utilisateur)
        _programmer_email(utilisateur, lien, creation=True)
    return utilisateur, lien


def modifier(acteur, cible, donnees, request=None):
    _verifier_gerable(cible)
    if cible.pk == acteur.pk and ({"service", "date_expiration"} & set(donnees)):
        raise ErreurAdministration(
            "Vous ne pouvez pas modifier votre propre service ni votre date d'expiration."
        )
    avant, apres = {}, {}
    for champ in CHAMPS_SIMPLES:
        if champ in donnees and getattr(cible, champ) != donnees[champ]:
            avant[champ], apres[champ] = getattr(cible, champ), donnees[champ]
            setattr(cible, champ, donnees[champ])
    if "service" in donnees:
        ancien = cible.service.code if cible.service_id else None
        nouveau = donnees["service"].code if donnees["service"] else None
        if ancien != nouveau:
            avant["service"], apres["service"] = ancien, nouveau
            cible.service = donnees["service"]
    if "date_expiration" in donnees:
        ancien = _jour(cible.date_expiration)
        nouveau = donnees["date_expiration"]
        nouveau_iso = nouveau.isoformat() if nouveau else None
        if ancien != nouveau_iso:
            avant["date_expiration"], apres["date_expiration"] = ancien, nouveau_iso
            cible.date_expiration = _fin_de_journee(nouveau)
    if not apres:
        return cible
    with transaction.atomic():
        cible.save()
        journaliser(
            AuditLog.Action.MODIFICATION,
            utilisateur=acteur,
            objet=cible,
            request=request,
            ancienne_valeur=avant,
            nouvelle_valeur=apres,
        )
    return cible


def definir_roles(acteur, cible, codes, request=None):
    _verifier_gerable(cible)
    if cible.pk == acteur.pk:
        raise ErreurAdministration("Vous ne pouvez pas modifier vos propres rôles.")
    voulus = set(codes)
    if not voulus <= set(ROLES_ATTRIBUABLES):
        raise ErreurAdministration("Rôle non attribuable depuis l'application.")
    actuels = roles_du_compte(cible) & set(ROLES_ATTRIBUABLES)
    if voulus == actuels:
        return cible
    with transaction.atomic():
        for code in voulus - actuels:
            roles.attribuer_role(cible, code)
        for code in actuels - voulus:
            roles.retirer_role(cible, code)
        journaliser(
            AuditLog.Action.MODIFICATION_PERMISSIONS,
            utilisateur=acteur,
            objet=cible,
            request=request,
            ancienne_valeur={"roles": sorted(actuels)},
            nouvelle_valeur={"roles": sorted(voulus)},
        )
    return cible


def changer_activation(acteur, cible, actif, request=None):
    _verifier_gerable(cible)
    if cible.pk == acteur.pk:
        raise ErreurAdministration("Vous ne pouvez pas désactiver votre propre compte.")
    if cible.is_active == actif:
        raise ErreurAdministration("Le compte est déjà dans cet état.")
    with transaction.atomic():
        cible.is_active = actif
        cible.save(update_fields=["is_active"])
        journaliser(
            AuditLog.Action.MODIFICATION,
            utilisateur=acteur,
            objet=cible,
            request=request,
            ancienne_valeur={"is_active": not actif},
            nouvelle_valeur={"is_active": actif},
        )
    return cible


def deverrouiller(acteur, cible, request=None):
    """Le déverrouillage est un événement du journal : il déplace le point de départ du décompte."""
    _verifier_gerable(cible)
    if not est_verrouille(cible.username):
        raise ErreurAdministration("Ce compte n'est pas verrouillé.")
    journaliser(
        AuditLog.Action.MODIFICATION,
        utilisateur=acteur,
        objet=cible,
        request=request,
        nouvelle_valeur={"deverrouillage": cible.username},
    )
    return cible


def envoyer_lien(acteur, cible, request=None):
    """Envoie un lien d'activation (compte sans mot de passe) ou de réinitialisation. Renvoie le lien."""
    _verifier_gerable(cible)
    if not cible.is_active:
        raise ErreurAdministration("Réactivez le compte avant d'envoyer un lien.")
    if cible.est_expire():
        raise ErreurAdministration("Le compte est expiré : modifiez d'abord sa date d'expiration.")
    creation = not cible.has_usable_password()
    with transaction.atomic():
        lien = lien_definition(cible)
        journaliser(
            AuditLog.Action.MODIFICATION,
            utilisateur=acteur,
            objet=cible,
            request=request,
            nouvelle_valeur={"lien_definition_envoye": True},
        )
        _programmer_email(cible, lien, creation=creation)
    return lien

# --------------------------------------------------------------------------- #
# Suppression logique et anonymisation d'un compte
# --------------------------------------------------------------------------- #
def supprimer_logiquement(acteur, cible, motif, request=None):
    """
    Révoque définitivement l'accès à un compte sans effacer ses références
    dans les documents, publications, validations et journaux historiques.
    L'opération peut viser le compte de l'acteur lui-même.
    """

    exiger_administrateur(acteur, request)

    motif = (motif or "").strip()
    if len(motif) < 10 or len(motif) > 1000:
        raise ErreurAdministration(
            "Le motif doit comporter entre 10 et 1 000 caractères."
        )

    with transaction.atomic():
        cible = Utilisateur.objects.select_for_update().get(pk=cible.pk)
        _verifier_gerable(cible)

        maintenant = timezone.now()
        ancien_username = cible.username
        anciens_roles = sorted(roles_du_compte(cible))
        ancienne_photo = cible.photo_profil
        compte_propre = cible.pk == acteur.pk

        # Journaliser avant l'anonymisation afin de conserver l'identité
        # historique de la cible et celle de l'administrateur demandeur.
        journaliser(
            AuditLog.Action.SUPPRESSION_LOGIQUE,
            utilisateur=acteur,
            objet=cible,
            request=request,
            ancienne_valeur={
                "username": ancien_username,
                "roles": anciens_roles,
            },
            nouvelle_valeur={
                "suppression_logique": True,
                "motif": motif,
                "compte_propre": compte_propre,
            },
        )

        # Supprimer les facteurs d'authentification de ce compte.
        AppareilTOTP.objects.filter(utilisateur=cible).delete()
        CodeSecours.objects.filter(utilisateur=cible).delete()

        # Retirer tous les rôles et permissions individuels.
        cible.groups.clear()
        cible.user_permissions.clear()

        # Supprimer la photo du stockage privé après validation DB.
        if ancienne_photo:
            def nettoyer_photo(chemin=ancienne_photo, pk=cible.pk):
                try:
                    from . import photos
                    photos.supprimer_photo(chemin)
                except OSError:
                    logger.exception(
                        "Impossible de supprimer la photo du compte %s.",
                        pk,
                    )

            transaction.on_commit(nettoyer_photo)

        # Générer des identifiants techniques uniques et non réutilisables.
        suffixe = uuid.uuid4().hex[:12]
        cible.username = f"compte_supprime_{cible.pk}_{suffixe}"
        cible.email = (
            f"supprime-{cible.pk}-{suffixe}@compte-invalide.invalid"
        )

        # Anonymiser les informations du profil.
        cible.first_name = ""
        cible.last_name = ""
        cible.matricule = ""
        cible.service = None
        cible.photo_profil = ""

        # Révoquer les accès et les deux mots de passe.
        cible.is_active = False
        cible.is_staff = False
        cible.set_unusable_password()
        cible.mot_de_passe_secondaire = ""

        cible.mdp_change_le = maintenant
        cible.date_expiration = maintenant
        cible.last_login = None
        cible.supprime_le = maintenant

        cible.save(
            update_fields=[
                "username",
                "email",
                "first_name",
                "last_name",
                "matricule",
                "service",
                "photo_profil",
                "is_active",
                "is_staff",
                "password",
                "mot_de_passe_secondaire",
                "mdp_change_le",
                "date_expiration",
                "last_login",
                "supprime_le",
            ]
        )

    return compte_propre
