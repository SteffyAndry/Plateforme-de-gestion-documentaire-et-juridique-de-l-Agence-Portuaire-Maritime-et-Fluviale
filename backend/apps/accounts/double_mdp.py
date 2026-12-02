import time
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.audit.models import AuditLog
from apps.audit.services import journaliser

from . import roles

ROLES_EXIGEANT = frozenset({
    roles.ADMIN_APPLICATIF,
    roles.ADMIN_SYSTEME,
})

CLE_SESSION = "double_mdp_en_attente"
VALIDITE_ATTENTE = timedelta(minutes=5)
BACKEND = "apps.accounts.backends.BackendAvecExpiration"


class ErreurDoubleMotDePasse(Exception):
    pass


def est_exige(utilisateur):
    # Le même interrupteur de sécurité existant active cette exigence.
    # Seuls les rôles applicatifs et système sont concernés.
    if not getattr(settings, "MFA_ADMIN_OBLIGATOIRE", False):
        return False
    return bool(roles.roles_de(utilisateur) & ROLES_EXIGEANT)


def mot_de_passe_configure(utilisateur):
    return bool(getattr(utilisateur, "mot_de_passe_secondaire", ""))


def ouvrir_attente(request, utilisateur):
    request.session.pop("mfa_en_attente", None)
    request.session.pop("mfa_ok", None)
    request.session.pop("double_mdp_ok", None)
    request.session[CLE_SESSION] = {
        "uid": utilisateur.pk,
        "ts": time.time(),
    }


def utilisateur_en_attente(request):
    donnees = request.session.get(CLE_SESSION)

    if not isinstance(donnees, dict):
        return None

    try:
        ecoule = time.time() - float(donnees.get("ts", 0))
        uid = donnees.get("uid")
    except (TypeError, ValueError, OverflowError):
        request.session.pop(CLE_SESSION, None)
        return None

    if ecoule < 0 or ecoule > VALIDITE_ATTENTE.total_seconds():
        request.session.pop(CLE_SESSION, None)
        return None

    from .models import Utilisateur

    utilisateur = Utilisateur.objects.filter(
        pk=uid,
        is_active=True,
    ).first()

    if (
        utilisateur is None
        or utilisateur.est_expire()
        or not est_exige(utilisateur)
    ):
        request.session.pop(CLE_SESSION, None)
        return None

    return utilisateur


def demarrer_second_facteur(request, utilisateur):
    ouvrir_attente(request, utilisateur)
    return {
        "double_mdp": (
            "verification"
            if mot_de_passe_configure(utilisateur)
            else "configuration"
        )
    }


def configurer(utilisateur, nouveau, request=None):
    if not est_exige(utilisateur):
        raise ErreurDoubleMotDePasse("Opération non autorisée.")

    if mot_de_passe_configure(utilisateur):
        raise ErreurDoubleMotDePasse(
            "Le mot de passe secondaire est déjà configuré."
        )

    if utilisateur.check_password(nouveau):
        raise ValidationError({
            "nouveau": [
                "Le mot de passe secondaire doit être différent du mot de passe principal."
            ]
        })

    validate_password(nouveau, utilisateur)

    with transaction.atomic():
        utilisateur.mot_de_passe_secondaire = make_password(nouveau)
        utilisateur.save(update_fields=["mot_de_passe_secondaire"])

        journaliser(
            AuditLog.Action.MODIFICATION,
            utilisateur=utilisateur,
            objet=utilisateur,
            request=request,
            nouvelle_valeur={"double_mdp": "configure"},
        )


def verifier(utilisateur, valeur):
    empreinte = getattr(utilisateur, "mot_de_passe_secondaire", "")
    if not empreinte:
        return False
    return check_password(valeur, empreinte)


def changer(utilisateur, actuel, nouveau, request=None):
    """Remplace le mot de passe secondaire après vérification de l'ancien."""

    if not (roles.roles_de(utilisateur) & ROLES_EXIGEANT):
        raise ErreurDoubleMotDePasse("Opération non autorisée.")

    if not mot_de_passe_configure(utilisateur):
        raise ErreurDoubleMotDePasse(
            "Aucun mot de passe secondaire n'est configuré."
        )

    if not verifier(utilisateur, actuel):
        return False

    if utilisateur.check_password(nouveau):
        raise ValidationError({
            "nouveau": [
                "Le mot de passe secondaire doit être différent du mot de passe principal."
            ]
        })

    if verifier(utilisateur, nouveau):
        raise ValidationError({
            "nouveau": [
                "Le nouveau mot de passe doit être différent du mot de passe secondaire actuel."
            ]
        })

    validate_password(nouveau, utilisateur)

    with transaction.atomic():
        utilisateur.mot_de_passe_secondaire = make_password(nouveau)
        utilisateur.save(update_fields=["mot_de_passe_secondaire"])

        journaliser(
            AuditLog.Action.MODIFICATION,
            utilisateur=utilisateur,
            objet=utilisateur,
            request=request,
            nouvelle_valeur={"double_mdp": "modifie"},
        )

    return True


def terminer_connexion(request, utilisateur):
    request.session.pop(CLE_SESSION, None)
    request.session.pop("mfa_en_attente", None)
    request.session.pop("mfa_ok", None)

    login(request, utilisateur, backend=BACKEND)

    request.session["double_mdp_ok"] = True
