"""Gestion sécurisée des erreurs applicatives (cahier des charges §23, §28, §41).

Principes : aucune trace technique, aucun nom de fichier ni message interne n'est renvoyé au client.
Il reçoit une référence courte ; la trace complète est écrite dans le journal applicatif sous cette
même référence (logs/jdoc.log), ce qui permet à l'équipe informatique de retrouver l'incident.
"""

import logging
import uuid

from django.http import HttpResponse, HttpResponseNotFound, JsonResponse
from rest_framework.response import Response
from rest_framework.views import exception_handler as gestionnaire_drf

journal = logging.getLogger("jdoc.erreurs")

MESSAGE_ERREUR = "Une erreur interne est survenue."
MESSAGE_INTROUVABLE = "Ressource introuvable."
MESSAGE_CSRF = "La vérification de sécurité a échoué. Rechargez la page puis réessayez."


def _reference():
    return uuid.uuid4().hex[:10].upper()


def gestionnaire_exceptions(exc, context):
    """Gestionnaire d'exceptions DRF : comportement habituel, sauf pour les erreurs imprévues."""
    reponse = gestionnaire_drf(exc, context)
    if reponse is not None:
        return reponse
    reference = _reference()
    requete = context.get("request")
    utilisateur = getattr(getattr(requete, "user", None), "pk", None)
    journal.error(
        "Erreur interne [%s] %s %s (utilisateur=%s)",
        reference,
        getattr(requete, "method", "?"),
        getattr(requete, "path", "?"),
        utilisateur,
        exc_info=exc,
    )
    return Response({"detail": MESSAGE_ERREUR, "reference": reference}, status=500)


def erreur_500(request, *args, **kwargs):
    """Erreur hors DRF. La trace est déjà écrite par le journal « django.request »."""
    reference = _reference()
    journal.error(
        "Erreur interne [%s] %s %s (trace dans django.request)",
        reference,
        request.method,
        request.path,
    )
    if request.path.startswith("/api/"):
        return JsonResponse({"detail": MESSAGE_ERREUR, "reference": reference}, status=500)
    return HttpResponse(
        f"{MESSAGE_ERREUR} Référence : {reference}",
        status=500,
        content_type="text/plain; charset=utf-8",
    )


def introuvable(request, exception=None):
    if request.path.startswith("/api/"):
        return JsonResponse({"detail": MESSAGE_INTROUVABLE}, status=404)
    return HttpResponseNotFound("Page introuvable.", content_type="text/plain; charset=utf-8")


def csrf_refuse(request, reason=""):
    return JsonResponse({"detail": MESSAGE_CSRF}, status=403)