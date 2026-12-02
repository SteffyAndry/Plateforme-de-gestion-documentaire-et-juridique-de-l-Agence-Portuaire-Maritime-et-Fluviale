"""Verrouillage d'un identifiant après des échecs de connexion répétés (cahier des charges §22).

Le compteur est calculé à partir du journal d'audit : échecs (ECHEC_CONNEXION) des
VERROUILLAGE_DUREE_MINUTES dernières minutes, depuis la dernière connexion réussie ou le dernier
déverrouillage par un administrateur (événement MODIFICATION portant {"deverrouillage": identifiant}).
Le journal étant en ajout seul, un déverrouillage ne supprime rien : il déplace seulement le point
de départ du décompte.
"""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.audit.models import AuditLog


def _max_echecs():
    return getattr(settings, "VERROUILLAGE_MAX_ECHECS", 5)


def _duree():
    return timedelta(minutes=getattr(settings, "VERROUILLAGE_DUREE_MINUTES", 15))


def _dernier(evenements):
    return evenements.order_by("-horodatage").values_list("horodatage", flat=True).first()


def est_verrouille(username):
    """Vrai si l'identifiant a atteint le nombre maximal d'échecs dans la fenêtre."""
    if not username:
        return False
    depuis = timezone.now() - _duree()
    evenements = AuditLog.objects.filter(horodatage__gte=depuis)
    reperes = [
        _dernier(evenements.filter(action=AuditLog.Action.CONNEXION, username_snapshot=username)),
        _dernier(
            evenements.filter(
                action=AuditLog.Action.MODIFICATION,
                objet_type="accounts.utilisateur",
                nouvelle_valeur__deverrouillage=username,
            )
        ),
    ]
    echecs = evenements.filter(action=AuditLog.Action.ECHEC_CONNEXION, username_snapshot=username)
    for repere in reperes:
        if repere is not None:
            echecs = echecs.filter(horodatage__gt=repere)
    return echecs.count() >= _max_echecs()
