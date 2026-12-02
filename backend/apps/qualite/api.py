"""API du contrôle qualité : réservée au Service juridique (agents juridiques et responsable)."""

from django.core.exceptions import PermissionDenied
from django.http import Http404
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import roles
from apps.audit.models import AuditLog
from apps.audit.services import journaliser

from . import services

JURIDIQUES = frozenset({roles.AGENT_JURIDIQUE, roles.RESPONSABLE_JURIDIQUE})


def _exiger(request):
    if roles.roles_de(request.user) & JURIDIQUES:
        return
    journaliser(
        AuditLog.Action.REFUS_ACCES,
        utilisateur=request.user,
        objet_type="qualite.corpus",
        request=request,
        resultat=AuditLog.Resultat.REFUS,
        nouvelle_valeur={"action_demandee": "CONSULTER_QUALITE"},
    )
    raise PermissionDenied("Accès refusé.")


def _sans_cache(reponse):
    reponse["Cache-Control"] = "private, no-store"
    return reponse


class PaginationQualite(PageNumberPagination):
    page_size = 20
    page_size_query_param = "taille"
    max_page_size = 50


class SyntheseView(APIView):
    def get(self, request):
        _exiger(request)
        return _sans_cache(
            Response(
                {
                    "total_textes": services.base().count(),
                    "seuil_ocr": services.seuil_ocr(),
                    "indicateurs": services.indicateurs(),
                    "anomalies": services.synthese_anomalies(),
                }
            )
        )


class AnomalieView(APIView):
    def get(self, request, code):
        _exiger(request)
        anomalie = services.anomalie(code)
        if anomalie is None:
            raise Http404
        documents = (
            anomalie.requete()
            .select_related("texte_juridique__statut", "version_courante")
            .order_by("-updated_at", "-pk")
        )
        pagination = PaginationQualite()
        page = pagination.paginate_queryset(documents, request, view=self)
        return _sans_cache(pagination.get_paginated_response(services.lignes(code, list(page))))
