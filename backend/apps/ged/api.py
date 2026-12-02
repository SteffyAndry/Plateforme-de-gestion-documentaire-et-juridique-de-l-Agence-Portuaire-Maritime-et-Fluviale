from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import FileResponse, Http404
from tempfile import SpooledTemporaryFile
from pypdf import PdfReader, PdfWriter
from django.shortcuts import get_object_or_404
from django.urls import reverse
from rest_framework import generics, serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied as DRFPermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts import roles
from apps.accounts.controle import exiger_acces
from apps.accounts.models import Service
from apps.accounts.policy import Action, queryset_visible, services_accessibles
from apps.audit.models import AuditLog
from apps.audit.services import journaliser
from apps.referentiels.codes import code_document
from apps.referentiels.models import Categorie, Langue, NiveauConfidentialite, RegleConservation, TypeDocument

from . import fichiers, services, purge
from .suppression import SuppressionDefinitiveRefusee, diagnostiquer_eligibilite
from .models import Document, Dossier, Version

MIMES_CONSULTABLES = frozenset({
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/gif",
    "image/webp",
    "image/bmp",
})

RELATIONS = ("type_document", "categorie", "service", "niveau_confidentialite", "dossier", "regle_conservation")


class DocumentSerializer(serializers.ModelSerializer):
    code = serializers.SerializerMethodField()
    type_document = serializers.StringRelatedField()
    categorie = serializers.StringRelatedField()
    service = serializers.StringRelatedField()
    service_code = serializers.CharField(source="service.code", read_only=True)
    niveau_confidentialite = serializers.StringRelatedField()
    dossier = serializers.SerializerMethodField()
    dossier_public_id = serializers.SerializerMethodField()
    regle_conservation = serializers.StringRelatedField(allow_null=True)
    conservation_jusqua = serializers.DateField(allow_null=True, read_only=True)
    regle_conservation_code = serializers.SerializerMethodField()

    def get_dossier(self, obj):
        return obj.dossier.nom if obj.dossier_id else None

    def get_dossier_public_id(self, obj):
        return str(obj.dossier.public_id) if obj.dossier_id else None

    def get_regle_conservation_code(self, obj):
        return obj.regle_conservation.code if obj.regle_conservation_id else None

    def get_code(self, obj):
        return code_document(obj)

    class Meta:
        model = Document
        fields = [
            "public_id",
            "titre",
            "description",
            "code",
            "type_document",
            "categorie",
            "service",
            "service_code",
            "niveau_confidentialite",
            "dossier",
            "dossier_public_id",
            "regle_conservation",
            "regle_conservation_code",
            "conservation_jusqua",
            "auteur",
            "reference",
            "source",
            "date_document",
            "etat_cycle",
            "est_juridique",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class DocumentMetadataWriteSerializer(serializers.ModelSerializer):
    """Modification limitée au dossier et aux métadonnées de conservation."""

    dossier = serializers.SlugRelatedField(
        slug_field="public_id",
        queryset=Dossier.objects.filter(etat=Dossier.Etat.ACTIF),
        required=False,
        allow_null=True,
    )
    regle_conservation = serializers.SlugRelatedField(
        slug_field="code",
        queryset=RegleConservation.objects.filter(actif=True),
        required=False,
        allow_null=True,
    )
    conservation_jusqua = serializers.DateField(required=False, allow_null=True)

    class Meta:
        model = Document
        fields = ["dossier", "regle_conservation", "conservation_jusqua"]

    def validate(self, attrs):
        if "dossier" in attrs and attrs["dossier"] is not None:
            dossier = attrs["dossier"]
            document = self.instance
            utilisateur = self.context["request"].user
            if dossier.service_id != document.service_id:
                raise serializers.ValidationError(
                    {"dossier": "Le dossier doit appartenir au même service que le document."}
                )
            if dossier.service_id not in services_accessibles(utilisateur):
                raise serializers.ValidationError(
                    {"dossier": "Vous ne pouvez pas rattacher ce document à ce dossier."}
                )
        return attrs

class VersionSerializer(serializers.ModelSerializer):
    auteur = serializers.CharField(source="auteur.username", read_only=True)
    fichier_url = serializers.SerializerMethodField()
    consulter_url = serializers.SerializerMethodField()

    def get_fichier_url(self, obj):
        return reverse(
            "api-document-version-fichier",
            kwargs={
                "public_id": obj.document.public_id,
                "numero": obj.numero,
            },
        )

    def get_consulter_url(self, obj):
        return reverse(
            "api-document-version-consulter",
            kwargs={
                "public_id": obj.document.public_id,
                "numero": obj.numero,
            },
        )

    class Meta:
        model = Version
        fields = [
            "numero",
            "nom_original",
            "mime",
            "taille_octets",
            "sha256",
            "statut",
            "est_original",
            "motif",
            "auteur",
            "date_validation",
            "created_at",
            "fichier_url",
            "consulter_url",
        ]
        read_only_fields = fields


def _par_code(modele, **extra):
    return serializers.SlugRelatedField(
        slug_field="code", queryset=modele.objects.filter(actif=True), **extra
    )


class DepotSerializer(serializers.Serializer):
    """Dépôt d'un nouveau document : les référentiels sont désignés par leur code."""

    fichier = serializers.FileField()
    titre = serializers.CharField(max_length=500)
    type_document = _par_code(TypeDocument, required=False)
    niveau_confidentialite = _par_code(NiveauConfidentialite)
    service = _par_code(Service, required=False)
    dossier = serializers.SlugRelatedField(
        slug_field="public_id",
        queryset=Dossier.objects.filter(etat=Dossier.Etat.ACTIF),
        required=False,
        allow_null=True,
    )
    categorie = _par_code(Categorie, required=False, allow_null=True)
    langue = _par_code(Langue, required=False, allow_null=True)
    description = serializers.CharField(required=False, allow_blank=True)
    auteur = serializers.CharField(max_length=255, required=False, allow_blank=True)
    source = serializers.CharField(max_length=500, required=False, allow_blank=True)
    reference = serializers.CharField(max_length=255, required=False, allow_blank=True)
    date_document = serializers.DateField(required=False, allow_null=True)
    est_juridique = serializers.BooleanField(default=False)
    motif = serializers.CharField(max_length=1000, allow_blank=True, default="")

    def validate(self, donnees):
        utilisateur = self.context["request"].user
        service = donnees.get("service") or utilisateur.service
        if service is None:
            raise serializers.ValidationError({"service": "Aucun service rattaché à votre compte."})
        if service.pk not in services_accessibles(utilisateur):
            raise serializers.ValidationError({"service": "Service non autorisé pour ce dépôt."})
        dossier = donnees.get("dossier")
        if dossier is not None and dossier.service_id != service.pk:
            raise serializers.ValidationError(
                {"dossier": "Le dossier doit appartenir au même service que le document."}
            )

        # Compatibilité : TypeDocument reste renseigné en base, mais n'est plus
        # demandé à l'utilisateur. La catégorie demeure le classement visible.
        if donnees.get("type_document") is None:
            code = "texte_juridique" if donnees.get("est_juridique", False) else "autre"
            type_document = TypeDocument.objects.filter(code=code, actif=True).first()
            if type_document is None:
                raise serializers.ValidationError(
                    {"type_document": f"Le type technique de compatibilité « {code} » est absent ou inactif."}
                )
            donnees["type_document"] = type_document

        donnees["service"] = service
        return donnees


class VersionDepotSerializer(serializers.Serializer):
    fichier = serializers.FileField()
    motif = serializers.CharField(max_length=1000, allow_blank=True, default="")


def _document_ou_404(public_id):
    return get_object_or_404(Document.objects.select_related(*RELATIONS), public_id=public_id)


class DocumentListView(generics.ListAPIView):
    """GET : documents consultables. POST : dépôt d'un nouveau document (multipart)."""

    serializer_class = DocumentSerializer
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        return queryset_visible(self.request.user).select_related(*RELATIONS)

    def post(self, request):
        # Contrôle de rôle d'abord : un refus est journalisé avant toute validation de formulaire.
        services.verifier_depot(request.user, False, request=request)
        entree = DepotSerializer(data=request.data, context={"request": request})
        entree.is_valid(raise_exception=True)
        donnees = dict(entree.validated_data)
        fichier = donnees.pop("fichier")
        motif = donnees.pop("motif", "") or "Dépôt initial"
        try:
            version = services.deposer_document(
                auteur=request.user, fichier=fichier, champs=donnees, motif=motif, request=request
            )
        except fichiers.FichierRefuse as erreur:
            return Response({"detail": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)
        document = Document.objects.select_related(*RELATIONS).get(pk=version.document_id)
        return Response(
            {
                "document": DocumentSerializer(document).data,
                "version": VersionSerializer(version).data,
            },
            status=status.HTTP_201_CREATED,
        )


class DocumentDetailView(generics.RetrieveAPIView):
    """Fiche d'un document. L'accès est vérifié côté serveur et journalisé."""

    serializer_class = DocumentSerializer

    def get_object(self):
        document = _document_ou_404(self.kwargs["public_id"])
        exiger_acces(self.request.user, Action.CONSULTER, document, request=self.request)
        return document


    def patch(self, request, public_id):
        document = _document_ou_404(public_id)

        # Champs que cette API autorise à modifier.
        champs_autorises = {
            "dossier",
            "regle_conservation",
            "conservation_jusqua",
        }

        # Champs de modification autorisés par cette API.
        champs_gestion_speciale = {
            "dossier",
            "regle_conservation",
            "conservation_jusqua",
        }

        champs_fournis = set(request.data.keys())

        if not champs_fournis:
            return Response(
                {"detail": "Aucune modification fournie."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        champs_inconnus = champs_fournis - champs_autorises
        if champs_inconnus:
            return Response(
                {"detail": "Certains champs ne sont pas modifiables."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Exception réservée au Responsable juridique sur les documents
        # juridiques actifs : conservation et rattachement à un dossier.
        roles_acteur = roles.roles_de(request.user)

        gestion_juridique_hors_workflow = (
            bool(champs_fournis)
            and champs_fournis.issubset(champs_gestion_speciale)
            and document.est_juridique
            and document.etat_cycle == Document.EtatCycle.ACTIF
            and roles_acteur == {roles.RESPONSABLE_JURIDIQUE}
        )

        if gestion_juridique_hors_workflow:
            exiger_acces(
                request.user,
                Action.CONSULTER,
                document,
                request=request,
            )
        else:
            exiger_acces(
                request.user,
                Action.MODIFIER,
                document,
                request=request,
            )


        entree = DocumentMetadataWriteSerializer(
            document,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        entree.is_valid(raise_exception=True)

        ancienne_valeur = {
            "dossier": str(document.dossier.public_id) if document.dossier_id else None,
            "regle_conservation": (
                document.regle_conservation.code
                if document.regle_conservation_id
                else None
            ),
            "conservation_jusqua": (
                document.conservation_jusqua.isoformat()
                if document.conservation_jusqua
                else None
            ),
        }

        document = entree.save()

        nouvelle_valeur = {
            "dossier": str(document.dossier.public_id) if document.dossier_id else None,
            "regle_conservation": (
                document.regle_conservation.code
                if document.regle_conservation_id
                else None
            ),
            "conservation_jusqua": (
                document.conservation_jusqua.isoformat()
                if document.conservation_jusqua
                else None
            ),
        }

        journaliser(
            AuditLog.Action.MODIFICATION_METADONNEES,
            utilisateur=request.user,
            objet=document,
            request=request,
            ancienne_valeur=ancienne_valeur,
            nouvelle_valeur=nouvelle_valeur,
        )

        document = _document_ou_404(public_id)
        return Response(DocumentSerializer(document).data)



class VersionListView(APIView):
    """GET : versions du document. POST : ajout d'une version (multipart)."""

    parser_classes = [MultiPartParser, FormParser]

    def get(self, request, public_id):
        document = _document_ou_404(public_id)
        exiger_acces(request.user, Action.CONSULTER, document, request=request)
        versions = document.versions.select_related("auteur", "document").order_by("numero")
        return Response(VersionSerializer(versions, many=True).data)

    def post(self, request, public_id):
        document = _document_ou_404(public_id)
        entree = VersionDepotSerializer(data=request.data)
        entree.is_valid(raise_exception=True)
        try:
            version = services.ajouter_version(
                document=document,
                fichier=entree.validated_data["fichier"],
                auteur=request.user,
                motif=entree.validated_data["motif"],
                request=request,
            )
        except fichiers.FichierRefuse as erreur:
            return Response({"detail": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(VersionSerializer(version).data, status=status.HTTP_201_CREATED)


class TelechargementView(APIView):
    """Téléchargement de l'original (version courante, ou version `numero`)."""

    def get(self, request, public_id, numero=None):
        document = _document_ou_404(public_id)
        exiger_acces(request.user, Action.TELECHARGER, document, request=request)

        if numero is None:
            version = document.version_courante
            if version is None:
                raise Http404
        else:
            version = get_object_or_404(document.versions, numero=numero)

        if not fichiers.empreinte_conforme(version.fichier_chemin, version.sha256):
            journaliser(
                AuditLog.Action.TELECHARGEMENT,
                utilisateur=request.user,
                objet=document,
                request=request,
                resultat=AuditLog.Resultat.ECHEC,
                nouvelle_valeur={
                    "version": version.numero,
                    "raison": "Fichier absent ou empreinte SHA-256 différente.",
                },
            )
            return Response(
                {"detail": "Intégrité du fichier compromise."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        reponse = FileResponse(
            open(fichiers.chemin_absolu(version.fichier_chemin), "rb"),
            as_attachment=True,
            filename=version.nom_original,
            content_type=version.mime,
        )
        reponse["X-Content-Type-Options"] = "nosniff"
        reponse["Cache-Control"] = "private, no-store"
        return reponse



class ConsultationView(APIView):
    """Affichage intégré de l'original, version courante ou version précise."""

    def get(self, request, public_id, numero=None):
        document = _document_ou_404(public_id)
        exiger_acces(request.user, Action.CONSULTER, document, request=request)

        if numero is None:
            version = document.version_courante
            if version is None:
                raise Http404
        else:
            version = get_object_or_404(document.versions, numero=numero)

        if version.mime not in MIMES_CONSULTABLES:
            journaliser(
                AuditLog.Action.CONSULTATION,
                utilisateur=request.user,
                objet=document,
                request=request,
                resultat=AuditLog.Resultat.ECHEC,
                nouvelle_valeur={
                    "version": version.numero,
                    "raison": "Format non pris en charge pour l'affichage intégré.",
                },
            )
            return Response(
                {"detail": "Aperçu indisponible pour ce format. Téléchargez le fichier."},
                status=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            )

        if not fichiers.empreinte_conforme(version.fichier_chemin, version.sha256):
            journaliser(
                AuditLog.Action.CONSULTATION,
                utilisateur=request.user,
                objet=document,
                request=request,
                resultat=AuditLog.Resultat.ECHEC,
                nouvelle_valeur={
                    "version": version.numero,
                    "raison": "Fichier absent ou empreinte SHA-256 différente.",
                },
            )
            return Response(
                {"detail": "Intégrité du fichier compromise."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        reponse = FileResponse(
            open(fichiers.chemin_absolu(version.fichier_chemin), "rb"),
            as_attachment=False,
            filename=version.nom_original,
            content_type=version.mime,
        )
        reponse["X-Content-Type-Options"] = "nosniff"
        reponse["Cache-Control"] = "private, no-cache"
        return reponse

class SuppressionDefinitiveSerializer(serializers.Serializer):
    """Motif obligatoire de la suppression definitive."""

    motif = serializers.CharField(
        max_length=2000,
        allow_blank=False,
        trim_whitespace=True,
    )


class SuppressionDefinitiveView(APIView):
    """
    Suppression definitive reservee au Responsable Juridique.

    Le fichier physique reste dans la file de nettoyage apres la transaction.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, public_id):
        """
        Diagnostic préalable en lecture seule.
        Seul le Responsable Juridique peut consulter ces informations.
        """

        if roles.RESPONSABLE_JURIDIQUE not in roles.roles_de(request.user):
            raise DRFPermissionDenied(
                "Seul le Responsable Juridique peut consulter "
                "l'éligibilité à la suppression définitive."
            )

        document = get_object_or_404(
            Document.objects.select_related("regle_conservation"),
            public_id=public_id,
        )

        resultat = diagnostiquer_eligibilite(
            document,
            request.user,
        )

        return Response(resultat, status=status.HTTP_200_OK)

    def post(self, request, public_id):
        # Verifier le role avant de rechercher le document.
        if roles.RESPONSABLE_JURIDIQUE not in roles.roles_de(request.user):
            journaliser(
                AuditLog.Action.REFUS_ACCES,
                utilisateur=request.user,
                objet_type="ged.document",
                objet_id=str(public_id),
                request=request,
                resultat=AuditLog.Resultat.ECHEC,
                nouvelle_valeur={
                    "action_demandee": "SUPPRESSION_DEFINITIVE",
                    "raison": "ROLE_RESPONSABLE_JURIDIQUE requis.",
                },
            )
            raise DRFPermissionDenied(
                "Seul le Responsable Juridique peut supprimer definitivement un document."
            )

        entree = SuppressionDefinitiveSerializer(data=request.data)
        entree.is_valid(raise_exception=True)

        document = get_object_or_404(
            Document.objects.only("pk"),
            public_id=public_id,
        )

        try:
            resultat = purge.supprimer_definitivement(
                document.pk,
                request.user,
                entree.validated_data["motif"],
                request=request,
            )
        except DjangoPermissionDenied as erreur:
            raise DRFPermissionDenied(str(erreur)) from erreur
        except SuppressionDefinitiveRefusee as erreur:
            return Response(
                {"detail": str(erreur)},
                status=status.HTTP_409_CONFLICT,
            )

        return Response(
            {
                "detail": (
                    "Suppression definitive effectuee. "
                    "Les fichiers sont en attente du nettoyage physique."
                ),
                "resultat": resultat,
            },
            status=status.HTTP_200_OK,
        )
