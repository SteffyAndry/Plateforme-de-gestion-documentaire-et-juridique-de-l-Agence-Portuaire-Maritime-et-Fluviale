
import ipaddress

from .models import AuditLog


def adresse_ip(request):
    """Adresse IP du client. Derrière Nginx, X-Forwarded-For est écrasé par le proxy (non falsifiable)."""
    if request is None:
        return None

    transmis = request.META.get("HTTP_X_FORWARDED_FOR")
    brute = (
        transmis.split(",")[0].strip()
        if transmis
        else request.META.get("REMOTE_ADDR")
    )

    try:
        return str(ipaddress.ip_address(brute))
    except (ValueError, TypeError):
        return None


def journaliser(
    action,
    *,
    utilisateur=None,
    objet=None,
    objet_type="",
    objet_id="",
    request=None,
    resultat=AuditLog.Resultat.SUCCES,
    ancienne_valeur=None,
    nouvelle_valeur=None,
    username="",
):
    """Ajoute un événement au journal d'audit et le renvoie."""

    if request is not None and utilisateur is None:
        candidat = getattr(request, "user", None)
        if candidat is not None and candidat.is_authenticated:
            utilisateur = candidat

    if objet is not None:
        objet_type = objet._meta.label_lower
        objet_id = str(getattr(objet, "public_id", None) or objet.pk)

    if utilisateur is not None and not username:
        username = utilisateur.get_username()

    agent = (
        request.META.get("HTTP_USER_AGENT", "")[:300]
        if request is not None
        else ""
    )

    evenement = AuditLog.objects.create(
        action=action,
        utilisateur=utilisateur,
        username_snapshot=username[:150],
        objet_type=objet_type,
        objet_id=objet_id,
        ip=adresse_ip(request),
        user_agent=agent,
        resultat=resultat,
        ancienne_valeur=ancienne_valeur,
        nouvelle_valeur=nouvelle_valeur,
    )

    # PostgreSQL calcule le rang et les empreintes dans son trigger.
    # Recharge les valeurs réelles avant de renvoyer l'événement.
    evenement.refresh_from_db(
        fields=("rang", "hash_precedent", "hash_courant")
    )

    return evenement
