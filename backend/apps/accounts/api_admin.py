"""API d'administration des utilisateurs : réservée à l'administrateur applicatif (CDC §6.2, §21)."""

from django.conf import settings
from django.contrib.auth import logout
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from . import administration, roles
from .models import Service

Utilisateur = administration.Utilisateur
ErreurAdministration = administration.ErreurAdministration


class CreationSerializer(serializers.Serializer):
    username = serializers.CharField(
        max_length=150, validators=list(Utilisateur._meta.get_field("username").validators)
    )
    email = serializers.EmailField(max_length=254)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    matricule = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
    service = serializers.SlugRelatedField(
        slug_field="code",
        queryset=Service.objects.filter(actif=True),
        required=False,
        allow_null=True,
        default=None,
    )
    date_expiration = serializers.DateField(required=False, allow_null=True, default=None)
    roles = serializers.ListField(
        child=serializers.ChoiceField(choices=list(administration.ROLES_ATTRIBUABLES)),
        required=False,
        default=list,
    )

    def validate_username(self, valeur):
        if Utilisateur.objects.filter(username__iexact=valeur).exists():
            raise serializers.ValidationError("Cet identifiant existe déjà.")
        return valeur

    def validate_email(self, valeur):
        if Utilisateur.objects.filter(email__iexact=valeur).exists():
            raise serializers.ValidationError("Cette adresse e-mail est déjà utilisée.")
        return valeur

    def validate_date_expiration(self, valeur):
        if valeur is not None and valeur < timezone.localdate():
            raise serializers.ValidationError("La date d'expiration est déjà passée.")
        return valeur


class ModificationSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254, required=False)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    matricule = serializers.CharField(max_length=50, required=False, allow_blank=True)
    service = serializers.SlugRelatedField(
        slug_field="code", queryset=Service.objects.filter(actif=True), required=False, allow_null=True
    )
    date_expiration = serializers.DateField(required=False, allow_null=True)

    def validate_email(self, valeur):
        cible = self.context["cible"]
        if Utilisateur.objects.filter(email__iexact=valeur).exclude(pk=cible.pk).exists():
            raise serializers.ValidationError("Cette adresse e-mail est déjà utilisée.")
        return valeur


class RolesSerializer(serializers.Serializer):
    roles = serializers.ListField(
        child=serializers.ChoiceField(choices=list(administration.ROLES_ATTRIBUABLES))
    )


class SuppressionSerializer(serializers.Serializer):
    motif = serializers.CharField(
        min_length=10,
        max_length=1000,
        trim_whitespace=True,
    )
    confirmation = serializers.BooleanField()

    def validate_confirmation(self, valeur):
        if not valeur:
            raise serializers.ValidationError(
                "Vous devez confirmer explicitement la suppression."
            )
        return valeur


class PaginationUtilisateurs(PageNumberPagination):
    page_size = 20
    page_size_query_param = "taille"
    max_page_size = 50


def _sans_cache(reponse):
    reponse["Cache-Control"] = "private, no-store"
    return reponse


def _erreur(erreur):
    return Response({"detail": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)


def _cible(pk):
    return get_object_or_404(
        Utilisateur.objects.filter(supprime_le__isnull=True)
        .select_related("service")
        .prefetch_related("groups"),
        pk=pk,
    )


def _representation(request, pk):
    return _sans_cache(Response(administration.representer(_cible(pk), request.user)))


class OptionsView(APIView):
    def get(self, request):
        administration.exiger_administrateur(request.user, request)
        return _sans_cache(
            Response(
                {
                    "roles": [
                        {"code": code, "libelle": roles.ROLES[code]}
                        for code in administration.ROLES_ATTRIBUABLES
                    ],
                    "services": [
                        {"code": s.code, "libelle": s.libelle}
                        for s in Service.objects.filter(actif=True).order_by("libelle")
                    ],
                }
            )
        )


class ListeView(APIView):
    def get(self, request):
        administration.exiger_administrateur(request.user, request)
        parametres = request.query_params
        comptes = (
            Utilisateur.objects.filter(supprime_le__isnull=True)
            .select_related("service")
            .prefetch_related("groups")
            .order_by("username")
        )
        if parametres.get("q"):
            q = parametres["q"]
            comptes = comptes.filter(
                Q(username__icontains=q)
                | Q(first_name__icontains=q)
                | Q(last_name__icontains=q)
                | Q(email__icontains=q)
                | Q(matricule__icontains=q)
            )
        if parametres.get("role"):
            if parametres["role"] not in roles.ROLES:
                return Response({"role": ["Rôle inconnu."]}, status=status.HTTP_400_BAD_REQUEST)
            comptes = comptes.filter(groups__name=parametres["role"])
        if parametres.get("actif") in ("true", "false"):
            comptes = comptes.filter(is_active=parametres["actif"] == "true")
        if parametres.get("service"):
            comptes = comptes.filter(service__code=parametres["service"])
        pagination = PaginationUtilisateurs()
        page = pagination.paginate_queryset(comptes, request, view=self)
        return _sans_cache(
            pagination.get_paginated_response(
                [administration.representer(c, request.user) for c in page]
            )
        )

    def post(self, request):
        administration.exiger_administrateur(request.user, request)
        entree = CreationSerializer(data=request.data)
        entree.is_valid(raise_exception=True)
        donnees = dict(entree.validated_data)
        codes = donnees.pop("roles", [])
        try:
            utilisateur, lien = administration.creer(request.user, donnees, codes, request=request)
        except ErreurAdministration as erreur:
            return _erreur(erreur)
        return _sans_cache(
            Response(
                {
                    "utilisateur": administration.representer(_cible(utilisateur.pk), request.user),
                    "lien_definition": lien if settings.DEBUG else None,
                },
                status=status.HTTP_201_CREATED,
            )
        )


class DetailView(APIView):
    def get(self, request, pk):
        administration.exiger_administrateur(request.user, request)
        return _representation(request, pk)

    def patch(self, request, pk):
        administration.exiger_administrateur(request.user, request)
        cible = _cible(pk)
        if "username" in request.data:
            return Response(
                {"username": ["L'identifiant n'est pas modifiable."]}, status=status.HTTP_400_BAD_REQUEST
            )
        entree = ModificationSerializer(data=request.data, partial=True, context={"cible": cible})
        entree.is_valid(raise_exception=True)
        try:
            administration.modifier(request.user, cible, dict(entree.validated_data), request=request)
        except ErreurAdministration as erreur:
            return _erreur(erreur)
        return _representation(request, pk)


class RolesView(APIView):
    def post(self, request, pk):
        administration.exiger_administrateur(request.user, request)
        cible = _cible(pk)
        entree = RolesSerializer(data=request.data)
        entree.is_valid(raise_exception=True)
        try:
            administration.definir_roles(request.user, cible, entree.validated_data["roles"], request=request)
        except ErreurAdministration as erreur:
            return _erreur(erreur)
        return _representation(request, pk)


class ActionView(APIView):
    """Action sans corps : désactiver, réactiver, déverrouiller."""

    def executer(self, request, cible):
        raise NotImplementedError

    def post(self, request, pk):
        administration.exiger_administrateur(request.user, request)
        cible = _cible(pk)
        try:
            self.executer(request, cible)
        except ErreurAdministration as erreur:
            return _erreur(erreur)
        return _representation(request, pk)


class DesactiverView(ActionView):
    def executer(self, request, cible):
        administration.changer_activation(request.user, cible, False, request=request)


class ReactiverView(ActionView):
    def executer(self, request, cible):
        administration.changer_activation(request.user, cible, True, request=request)


class DeverrouillerView(ActionView):
    def executer(self, request, cible):
        administration.deverrouiller(request.user, cible, request=request)


class LienView(APIView):
    def post(self, request, pk):
        administration.exiger_administrateur(request.user, request)
        cible = _cible(pk)
        try:
            lien = administration.envoyer_lien(request.user, cible, request=request)
        except ErreurAdministration as erreur:
            return _erreur(erreur)
        return _sans_cache(
            Response(
                {
                    "utilisateur": administration.representer(_cible(pk), request.user),
                    "lien_definition": lien if settings.DEBUG else None,
                }
            )
        )

class SupprimerView(APIView):
    """Suppression logique réservée à l'administrateur applicatif."""

    def post(self, request, pk):
        administration.exiger_administrateur(request.user, request)
        cible = _cible(pk)

        entree = SuppressionSerializer(data=request.data)
        entree.is_valid(raise_exception=True)

        try:
            compte_propre = administration.supprimer_logiquement(
                request.user,
                cible,
                entree.validated_data["motif"],
                request=request,
            )
        except ErreurAdministration as erreur:
            return _erreur(erreur)

        # En cas d'auto-suppression, fermer la session Django.
        if compte_propre:
            logout(request._request)

        return _sans_cache(
            Response(
                {
                    "detail": "Le compte a été supprimé et anonymisé.",
                    "session_terminee": compte_propre,
                },
                status=status.HTTP_200_OK,
            )
        )
