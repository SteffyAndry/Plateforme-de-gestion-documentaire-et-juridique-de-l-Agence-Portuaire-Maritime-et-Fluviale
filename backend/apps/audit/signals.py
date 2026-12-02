from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .models import AuditLog
from .services import journaliser


@receiver(user_logged_in)
def enregistrer_connexion(sender, request, user, **kwargs):
    journaliser(AuditLog.Action.CONNEXION, utilisateur=user, request=request)


@receiver(user_logged_out)
def enregistrer_deconnexion(sender, request, user, **kwargs):
    if user is not None:
        journaliser(AuditLog.Action.DECONNEXION, utilisateur=user, request=request)


@receiver(user_login_failed)
def enregistrer_echec_connexion(sender, credentials, request=None, **kwargs):
    journaliser(
        AuditLog.Action.ECHEC_CONNEXION,
        username=str(credentials.get("username", "")),
        request=request,
        resultat=AuditLog.Resultat.ECHEC,
    )
