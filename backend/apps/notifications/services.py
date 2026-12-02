import logging

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from .models import Notification

logger = logging.getLogger(__name__)


def notifier(destinataire, type_notification, message, objet=None):
    """Crée une notification interne pour un utilisateur."""
    objet_type = objet_id = ""
    if objet is not None:
        objet_type = objet._meta.label_lower
        objet_id = str(getattr(objet, "public_id", None) or objet.pk)
    return Notification.objects.create(
        destinataire=destinataire,
        type=type_notification,
        message=message,
        objet_type=objet_type,
        objet_id=objet_id,
    )


def marquer_comme_lue(notification):
    if not notification.lue:
        notification.lue = True
        notification.lue_le = timezone.now()
        notification.save(update_fields=["lue", "lue_le"])
    return notification


def marquer_toutes_lues(utilisateur):
    """Marque toutes les notifications non lues de l'utilisateur. Renvoie leur nombre."""
    return Notification.objects.filter(destinataire=utilisateur, lue=False).update(
        lue=True, lue_le=timezone.now()
    )


def non_lues(utilisateur):
    return Notification.objects.filter(destinataire=utilisateur, lue=False)


def lien_interne(notification):
    """Chemin de l'interface vers l'objet concerné (documents uniquement), sinon chaîne vide."""
    if notification.objet_type == "ged.document" and notification.objet_id:
        return f"/interne/documents/{notification.objet_id}"
    return ""


def envoyer_email(notification):
    """Envoie l'e-mail institutionnel si l'option est activée. Renvoie True si le message est parti."""
    if not getattr(settings, "NOTIFICATIONS_EMAIL_ACTIVES", False):
        return False
    adresse = notification.destinataire.email
    if not adresse:
        return False
    corps = notification.message
    chemin = lien_interne(notification)
    if chemin:
        corps += f"\n\nOuvrir le document : {settings.SITE_URL.rstrip('/')}{chemin}"
    corps += "\n\n-- \nMessage automatique de JDoc APMF."
    try:
        send_mail(
            f"[JDoc APMF] {notification.get_type_display()}",
            corps,
            settings.DEFAULT_FROM_EMAIL,
            [adresse],
            fail_silently=False,
        )
    except Exception:  # noqa: BLE001 - un e-mail en échec ne doit jamais bloquer le métier
        logger.exception("E-mail de notification %s non envoyé", notification.pk)
        return False
    Notification.objects.filter(pk=notification.pk).update(email_envoye=True)
    return True
