"""API du circuit de validation, de la fiche juridique et de la file « à traiter »."""

from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import policy
from apps.accounts.policy import Action
from apps.audit.models import AuditLog
from apps.audit.services import journaliser
from apps.ged.models import Document
from apps.juridique.models import TexteJuridique
from apps.referentiels.models import Autorite, Domaine, Langue, NiveauConfidentialite, StatutJuridique, TypeTexte

from . import services


def _par_code(modele, **extra):
    return serializers.SlugRelatedField(
        slug_field="code", queryset=modele.objects.filter(actif=True), **extra
    )


class ActionSerializer(serializers.Serializer):
    commentaire = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")


class FicheSerializer(serializers.Serializer):
    """Les référentiels sont désignés par leur code. Les trois premiers champs sont obligatoires à la création."""

    type_texte = _par_code(TypeTexte)
    niveau_confidentialite = _par_code(NiveauConfidentialite, required=False)
    numero = serializers.CharField(max_length=100)
    annee = serializers.IntegerField(min_value=1800, max_value=2200, required=False, allow_null=True)
    titre_officiel = serializers.CharField(max_length=500)
    objet = serializers.CharField(required=False, allow_blank=True)
    date_texte = serializers.DateField(required=False, allow_null=True)
    date_publication = serializers.DateField(required=False, allow_null=True)
    date_entree_vigueur = serializers.DateField(required=False, allow_null=True)
    autorite = _par_code(Autorite, required=False, allow_null=True)
    domaine = _par_code(Domaine, required=False, allow_null=True)
    langue = _par_code(Langue, required=False, allow_null=True)
    source = serializers.CharField(required=False, allow_blank=True)
    reference_publication = serializers.CharField(max_length=255, required=False, allow_blank=True)
    statut = _par_code(StatutJuridique, required=False, allow_null=True)


class InformationsComplementairesSerializer(serializers.Serializer):
    """Même formulaire que la fiche juridique, mais facultatif pour la GED standard."""

    type_texte = _par_code(TypeTexte, required=False, allow_null=True)
    niveau_confidentialite = _par_code(NiveauConfidentialite, required=False)
    numero = serializers.CharField(max_length=100, required=False, allow_blank=True)
    annee = serializers.IntegerField(min_value=1800, max_value=2200, required=False, allow_null=True)
    titre_officiel = serializers.CharField(max_length=500, required=False, allow_blank=True)
    objet = serializers.CharField(required=False, allow_blank=True)
    date_texte = serializers.DateField(required=False, allow_null=True)
    date_publication = serializers.DateField(required=False, allow_null=True)
    date_entree_vigueur = serializers.DateField(required=False, allow_null=True)
    autorite = _par_code(Autorite, required=False, allow_null=True)
    domaine = _par_code(Domaine, required=False, allow_null=True)
    langue = _par_code(Langue, required=False, allow_null=True)
    source = serializers.CharField(required=False, allow_blank=True)
    reference_publication = serializers.CharField(max_length=255, required=False, allow_blank=True)
    statut = _par_code(StatutJuridique, required=False, allow_null=True)


def _document_lisible(request, public_id):
    """Le document, si l'utilisateur peut le consulter ; sinon refus journalisé (CDC §20, §40)."""
    document = get_object_or_404(Document.objects.select_related("niveau_confidentialite"), public_id=public_id)
    if not policy.peut(request.user, Action.CONSULTER, document):
        journaliser(
            AuditLog.Action.REFUS_ACCES,
            utilisateur=request.user,
            objet=document,
            request=request,
            resultat=AuditLog.Resultat.REFUS,
            nouvelle_valeur={"action_demandee": "CONSULTER"},
        )
        raise PermissionDenied("Accès refusé.")
    return document


def _erreur(erreur):
    return Response({"detail": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)


def _sans_cache(reponse):
    reponse["Cache-Control"] = "private, no-store"
    return reponse


class EtatWorkflowView(APIView):
    def get(self, request, public_id):
        document = _document_lisible(request, public_id)
        return _sans_cache(Response(services.detail(document, request.user)))


class ActionWorkflowView(APIView):
    def post(self, request, public_id, code):
        if code not in services.CODES:
            raise Http404
        document = _document_lisible(request, public_id)
        entree = ActionSerializer(data=request.data)
        entree.is_valid(raise_exception=True)
        try:
            services.appliquer(
                code, document, request.user, entree.validated_data["commentaire"], request=request
            )
        except services.ErreurWorkflow as erreur:
            return _erreur(erreur)
        document = Document.objects.get(pk=document.pk)
        return _sans_cache(Response(services.detail(document, request.user)))


class FicheJuridiqueView(APIView):
    def get(self, request, public_id):
        document = _document_lisible(request, public_id)
        representation = services.representer_fiche(document, request.user)
        representation["niveau_confidentialite"] = document.niveau_confidentialite.code
        return _sans_cache(Response(representation))

    def put(self, request, public_id):
        document = _document_lisible(request, public_id)
        if document.est_juridique:
            existante = TexteJuridique.objects.filter(document=document).exists()
            entree = FicheSerializer(data=request.data, partial=existante)
        else:
            entree = InformationsComplementairesSerializer(data=request.data, partial=True)
        entree.is_valid(raise_exception=True)
        donnees = dict(entree.validated_data)
        niveau_confidentialite = donnees.pop("niveau_confidentialite", None)
        try:
            services.enregistrer_fiche(
                document,
                request.user,
                donnees,
                request=request,
                niveau_confidentialite=niveau_confidentialite,
            )
            # Le service standard enregistre sur une autre instance du document.
            # Rafraîchir celle de la vue avant de renvoyer les métadonnées sauvegardées.
            document.refresh_from_db()
        except services.ErreurWorkflow as erreur:
            return _erreur(erreur)
        representation = services.representer_fiche(document, request.user)
        representation["niveau_confidentialite"] = document.niveau_confidentialite.code
        return _sans_cache(Response(representation))


class FileATraiterView(APIView):
    def get(self, request):
        return _sans_cache(Response({"groupes": services.file_a_traiter(request.user)}))
