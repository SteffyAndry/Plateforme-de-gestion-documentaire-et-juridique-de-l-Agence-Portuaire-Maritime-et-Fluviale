"""API des relations juridiques entre textes."""

from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ged.models import Document
from apps.referentiels.models import TypeRelation
from apps.workflow.api import _document_lisible

from . import services
from .models import RelationJuridique


class RelationSerializer(serializers.Serializer):
    type_relation = serializers.SlugRelatedField(
        slug_field="code", queryset=TypeRelation.objects.filter(actif=True)
    )
    cible = serializers.UUIDField()
    date_effet = serializers.DateField(required=False, allow_null=True)
    precision = serializers.CharField(required=False, allow_blank=True, max_length=2000)


def _sans_cache(reponse):
    reponse["Cache-Control"] = "private, no-store"
    return reponse


def _erreur(erreur):
    return Response({"detail": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)


def _relation_du_document(document, relation_id):
    relation = get_object_or_404(
        RelationJuridique.objects.select_related("texte_source", "texte_cible"), pk=relation_id
    )
    if document.pk not in (relation.texte_source.document_id, relation.texte_cible.document_id):
        raise Http404
    return relation


class RelationsView(APIView):
    def get(self, request, public_id):
        document = _document_lisible(request, public_id)
        return _sans_cache(Response(services.lister(document, request.user)))

    def post(self, request, public_id):
        document = _document_lisible(request, public_id)
        entree = RelationSerializer(data=request.data)
        entree.is_valid(raise_exception=True)
        donnees = entree.validated_data
        cible = Document.objects.select_related("niveau_confidentialite").filter(
            public_id=donnees["cible"]
        ).first()
        if cible is None:
            return Response({"cible": ["Texte cible introuvable."]}, status=status.HTTP_400_BAD_REQUEST)
        try:
            services.creer_relation(
                document=document,
                utilisateur=request.user,
                type_relation=donnees["type_relation"],
                cible_document=cible,
                date_effet=donnees.get("date_effet"),
                precision=donnees.get("precision", ""),
                request=request,
            )
        except services.ErreurRelation as erreur:
            return _erreur(erreur)
        return _sans_cache(
            Response(services.lister(document, request.user), status=status.HTTP_201_CREATED)
        )


class RelationDetailView(APIView):
    def delete(self, request, public_id, relation_id):
        document = _document_lisible(request, public_id)
        relation = _relation_du_document(document, relation_id)
        try:
            services.supprimer_relation(relation, document, request.user, request=request)
        except services.ErreurRelation as erreur:
            return _erreur(erreur)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ValiderRelationView(APIView):
    def post(self, request, public_id, relation_id):
        document = _document_lisible(request, public_id)
        relation = _relation_du_document(document, relation_id)
        try:
            services.valider_relation(relation, document, request.user, request=request)
        except services.ErreurRelation as erreur:
            return _erreur(erreur)
        return _sans_cache(Response(services.lister(document, request.user)))


class TextesView(APIView):
    """Recherche d'un texte à relier (numéro ou titre)."""

    def get(self, request):
        exclure = None
        brut = request.query_params.get("exclure")
        if brut:
            exclure = Document.objects.filter(public_id=brut).first()
        textes = services.chercher_textes(request.user, request.query_params.get("q", ""), exclure)
        return _sans_cache(Response({"textes": textes}))
