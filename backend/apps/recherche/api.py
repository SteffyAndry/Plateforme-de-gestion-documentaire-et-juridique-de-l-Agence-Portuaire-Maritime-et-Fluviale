"""API de recherche : interne (agents connectés) et publique (portail, sans compte)."""

from uuid import UUID

from django.urls import reverse
from django.utils.text import Truncator
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.policy import documents_publics, queryset_visible

from apps.referentiels.codes import code_document

from . import services
from .dossiers_publics import (
    construire_index_dossiers_publics,
    ids_dossiers_sous,
)


class CriteresPublicsSerializer(serializers.Serializer):
    """Critères acceptés par le portail public. Tout autre paramètre est ignoré."""

    q = serializers.CharField(required=False, allow_blank=True, max_length=200)
    type_document = serializers.CharField(required=False, max_length=50)
    type_texte = serializers.CharField(required=False, max_length=50)
    numero = serializers.CharField(required=False, max_length=100)
    annee = serializers.IntegerField(required=False, min_value=1800, max_value=2200)
    date = serializers.DateField(required=False)
    date_debut = serializers.DateField(required=False)
    date_fin = serializers.DateField(required=False)
    autorite = serializers.CharField(required=False, max_length=50)
    domaine = serializers.CharField(required=False, max_length=50)
    statut = serializers.CharField(required=False, max_length=50)
    categorie = serializers.CharField(required=False, max_length=50)
    juridique = serializers.ChoiceField(choices=["true", "false"], required=False)
    tri = serializers.ChoiceField(choices=services.TRIS, required=False)

    def validate(self, donnees):
        debut, fin = donnees.get("date_debut"), donnees.get("date_fin")
        if debut and fin and debut > fin:
            raise serializers.ValidationError(
                {"date_fin": "La date de fin précède la date de début."}
            )
        return donnees


class CriteresInternesSerializer(CriteresPublicsSerializer):
    service = serializers.CharField(required=False, max_length=50)
    niveau = serializers.CharField(required=False, max_length=50)
    auteur = serializers.CharField(required=False, max_length=255)


class PaginationRecherche(PageNumberPagination):
    page_size = 20
    page_size_query_param = "taille"
    max_page_size = 50


def _ref(valeur):
    if valeur is None:
        return None
    return {"code": getattr(valeur, "code", ""), "libelle": str(valeur)}


def _resultat(document, extrait, public):
    texte = getattr(document, "texte_juridique", None)
    resume = (texte.objet if texte and texte.objet else document.description) or ""
    reference = (
        texte.reference_publication if texte and texte.reference_publication else document.reference
    )
    donnees = {
        "public_id": str(document.public_id),
        "code": code_document(document),
        "titre": document.titre,
        "type": _ref(document.type_document),
        "est_juridique": document.est_juridique,
        "numero": texte.numero if texte else "",
        "annee": texte.annee if texte else None,
        "reference": reference,
        "date": document.date_ref,
        "statut": _ref(texte.statut) if texte else None,
        "date_derniere_verification": texte.date_derniere_verification if texte else None,
        "resume": Truncator(resume).chars(300),
        "extrait": extrait,
        "source": (texte.source if texte and texte.source else document.source),
    }
    rang = getattr(document, "rang", None)
    if rang is not None:
        donnees["pertinence"] = round(rang, 4)
    if not public:
        donnees["niveau_confidentialite"] = _ref(document.niveau_confidentialite)
        donnees["service"] = _ref(document.service)
        donnees["url"] = reverse("api-document", kwargs={"public_id": document.public_id})
    return donnees


def _repondre(vue, request, base, criteres, public):
    queryset = services.rechercher(base, criteres, public=public)
    paginateur = PaginationRecherche()
    page = paginateur.paginate_queryset(queryset, request, view=vue)
    extraits = services.extraits(page, criteres.get("q"), public=public)
    return paginateur.get_paginated_response(
        [_resultat(d, extraits.get(d.pk, ""), public) for d in page]
    )


class RechercheInterneView(APIView):
    """Recherche des agents : limitée aux documents que l'utilisateur a le droit de consulter."""

    def get(self, request):
        criteres = CriteresInternesSerializer(data=request.query_params)
        criteres.is_valid(raise_exception=True)
        base = queryset_visible(request.user)
        return _repondre(self, request, base, criteres.validated_data, public=False)


class RecherchePubliqueView(APIView):
    """Recherche du portail public : sans compte, uniquement les documents publiés."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        criteres = CriteresPublicsSerializer(data=request.query_params)
        criteres.is_valid(raise_exception=True)

        base = documents_publics()
        brut_dossier = (request.query_params.get("dossier") or "").strip()

        if brut_dossier:
            try:
                identifiant = str(UUID(brut_dossier))
            except (ValueError, TypeError, AttributeError):
                raise ValidationError(
                    {"dossier": "Identifiant de dossier invalide."}
                )

            index = construire_index_dossiers_publics()
            dossier = index["par_public_id"].get(identifiant)

            if dossier is None:
                raise NotFound(
                    "Dossier introuvable ou non accessible publiquement."
                )

            ids_visibles = ids_dossiers_sous(index, dossier["pk"])
            base = base.filter(dossier_id__in=ids_visibles)

        return _repondre(
            self,
            request,
            base,
            criteres.validated_data,
            public=True,
        )
