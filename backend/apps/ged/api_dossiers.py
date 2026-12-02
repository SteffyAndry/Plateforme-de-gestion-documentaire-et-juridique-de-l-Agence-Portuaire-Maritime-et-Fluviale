"""API de consultation et de création des dossiers GED."""

import hashlib

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView
from django.utils import timezone

from apps.accounts import roles
from apps.accounts.models import Service
from apps.accounts.policy import queryset_visible, services_accessibles
from apps.audit.models import AuditLog
from apps.audit.services import journaliser
from apps.referentiels.models import NiveauConfidentialite, RegleConservation

from . import services
from .models import Document, Dossier, DroitAcces


class DossierLectureSerializer(serializers.ModelSerializer):
    parent_public_id = serializers.SerializerMethodField()
    parent_nom = serializers.SerializerMethodField()
    service = serializers.CharField(source="service.libelle", read_only=True)
    service_code = serializers.CharField(source="service.code", read_only=True)
    niveau_confidentialite = serializers.CharField(
        source="niveau_confidentialite.libelle", read_only=True
    )
    niveau_confidentialite_code = serializers.CharField(
        source="niveau_confidentialite.code", read_only=True
    )

    class Meta:
        model = Dossier
        fields = [
            "public_id",
            "nom",
            "parent_public_id",
            "parent_nom",
            "service",
            "service_code",
            "niveau_confidentialite",
            "niveau_confidentialite_code",
            "etat",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_parent_public_id(self, obj):
        return str(obj.parent.public_id) if obj.parent_id else None

    def get_parent_nom(self, obj):
        return obj.parent.nom if obj.parent_id else None


class DossierCreationSerializer(serializers.Serializer):
    nom = serializers.CharField(max_length=255, trim_whitespace=True)
    service = serializers.SlugRelatedField(
        slug_field="code", queryset=Service.objects.filter(actif=True)
    )
    niveau_confidentialite = serializers.SlugRelatedField(
        slug_field="code", queryset=NiveauConfidentialite.objects.filter(actif=True)
    )
    parent = serializers.SlugRelatedField(
        slug_field="public_id",
        queryset=Dossier.objects.filter(etat=Dossier.Etat.ACTIF),
        required=False,
        allow_null=True,
    )

    def validate(self, attrs):
        utilisateur = self.context["request"].user
        service = attrs["service"]
        parent = attrs.get("parent")
        nom = attrs["nom"].strip()

        if not nom:
            raise serializers.ValidationError({"nom": "Le nom du dossier est obligatoire."})
        if service.pk not in services_accessibles(utilisateur):
            raise serializers.ValidationError(
                {"service": "Vous ne pouvez pas créer de dossier dans ce service."}
            )
        if parent is not None and parent.service_id != service.pk:
            raise serializers.ValidationError(
                {"parent": "Le dossier parent doit appartenir au même service."}
            )
        doublon = Dossier.objects.filter(
            service=service, parent=parent, nom=nom
        ).exclude(etat=Dossier.Etat.SUPPRIME_LOGIQUE)
        if doublon.exists():
            raise serializers.ValidationError(
                {"nom": "Un dossier portant ce nom existe déjà à cet emplacement."}
            )
        attrs["nom"] = nom
        return attrs


class DossierListCreateView(APIView):
    """GET liste les dossiers accessibles ; POST crée un dossier actif."""

    def _exiger_role_contenu(self, request):
        if roles.roles_de(request.user) & services.ROLES_CONTENU:
            return
        journaliser(
            AuditLog.Action.REFUS_ACCES,
            utilisateur=request.user,
            objet_type="ged.dossier",
            request=request,
            resultat=AuditLog.Resultat.REFUS,
            nouvelle_valeur={"action_demandee": "GERER_DOSSIERS"},
        )
        raise PermissionDenied("Vous n'êtes pas autorisé à gérer les dossiers GED.")

    def get(self, request):
        self._exiger_role_contenu(request)
        service_ids = services_accessibles(request.user)
        dossiers = (
            Dossier.objects.filter(service_id__in=service_ids)
            .exclude(etat=Dossier.Etat.SUPPRIME_LOGIQUE)
            .select_related("parent", "service", "niveau_confidentialite")
            .order_by("chemin")
        )
        return Response(DossierLectureSerializer(dossiers, many=True).data)

    def post(self, request):
        self._exiger_role_contenu(request)
        entree = DossierCreationSerializer(data=request.data, context={"request": request})
        entree.is_valid(raise_exception=True)
        donnees = entree.validated_data
        try:
            with transaction.atomic():
                dossier = Dossier.objects.create(
                    nom=donnees["nom"],
                    parent=donnees.get("parent"),
                    service=donnees["service"],
                    niveau_confidentialite=donnees["niveau_confidentialite"],
                    proprietaire=request.user,
                    etat=Dossier.Etat.ACTIF,
                )
        except (IntegrityError, DjangoValidationError):
            return Response(
                {"nom": ["Impossible de créer ce dossier ; vérifiez son nom et son emplacement."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        journaliser(
            AuditLog.Action.CREATION,
            utilisateur=request.user,
            objet=dossier,
            request=request,
            nouvelle_valeur={
                "nom": dossier.nom,
                "service": dossier.service.code,
                "parent": str(dossier.parent.public_id) if dossier.parent_id else None,
            },
        )
        dossier = Dossier.objects.select_related(
            "parent", "service", "niveau_confidentialite"
        ).get(pk=dossier.pk)
        return Response(DossierLectureSerializer(dossier).data, status=status.HTTP_201_CREATED)


class DossierExplorateurView(APIView):
    # Lecture hiérarchique de la GED.
    # Les documents et leurs compteurs respectent queryset_visible.

    def get(self, request):
        DossierListCreateView._exiger_role_contenu(self, request)

        service_ids = services_accessibles(request.user)

        documents_visibles = queryset_visible(request.user).distinct()

        # Les dossiers des services accessibles restent visibles.
        # On ajoute les dossiers et leurs ancêtres lorsqu'ils contiennent
        # des documents que l'utilisateur est autorisé à consulter.
        dossiers_tous = list(
            Dossier.objects.exclude(etat=Dossier.Etat.SUPPRIME_LOGIQUE)
            .select_related("parent", "service", "niveau_confidentialite")
            .order_by("chemin")
        )

        dossiers_tous_par_id = {d.pk: d for d in dossiers_tous}

        ids_dossiers_visibles = {
            d.pk for d in dossiers_tous if d.service_id in service_ids
        }

        ids_dossiers_avec_documents = set(
            documents_visibles.exclude(dossier__isnull=True)
            .values_list("dossier_id", flat=True)
            .distinct()
        )

        for dossier_id in ids_dossiers_avec_documents:
            curseur = dossiers_tous_par_id.get(dossier_id)

            while curseur is not None:
                ids_dossiers_visibles.add(curseur.pk)
                curseur = dossiers_tous_par_id.get(curseur.parent_id)

        dossiers = [
            d for d in dossiers_tous
            if d.pk in ids_dossiers_visibles
        ]

        dossiers_par_id = {d.pk: d for d in dossiers}
        enfants_par_parent = {}

        for dossier in dossiers:
            enfants_par_parent.setdefault(dossier.parent_id, []).append(dossier)

        # Nombre de documents directement présents dans chaque dossier.
        ids_dossiers = list(dossiers_par_id.keys())

        comptages = (
            documents_visibles
            .filter(dossier_id__in=ids_dossiers)
            .values("dossier_id")
            .annotate(nombre=Count("pk", distinct=True))
        )

        nombres_directs = {
            ligne["dossier_id"]: ligne["nombre"]
            for ligne in comptages
        }

        # Les compteurs totaux sont calculés de bas en haut.
        # Ils comprennent les documents des sous-dossiers, sans doublon.
        nombres_totaux = {
            dossier.pk: nombres_directs.get(dossier.pk, 0)
            for dossier in dossiers
        }

        for dossier in sorted(
            dossiers,
            key=lambda element: len(element.chemin),
            reverse=True,
        ):
            if dossier.parent_id in nombres_totaux:
                nombres_totaux[dossier.parent_id] += nombres_totaux[dossier.pk]

        def representer_dossier(dossier):
            resultat = dict(DossierLectureSerializer(dossier).data)
            resultat["nombre_documents_directs"] = nombres_directs.get(dossier.pk, 0)
            resultat["nombre_documents"] = nombres_totaux.get(dossier.pk, 0)
            resultat["nombre_sous_dossiers"] = len(
                enfants_par_parent.get(dossier.pk, [])
            )
            return resultat

        # Le dossier demandé doit exister dans le périmètre de services
        # déjà autorisé par l'API existante.
        identifiant = request.query_params.get("dossier")
        dossier_courant = None

        if identifiant:
            dossier_courant = next(
                (
                    dossier
                    for dossier in dossiers
                    if str(dossier.public_id) == identifiant
                ),
                None,
            )

            if dossier_courant is None:
                raise NotFound("Dossier introuvable ou inaccessible.")

        # Construction du fil d'Ariane.
        fil_ariane = []

        if dossier_courant is not None:
            ancetres = []
            curseur = dossier_courant

            while curseur is not None:
                ancetres.append({
                    "public_id": str(curseur.public_id),
                    "nom": curseur.nom,
                })
                curseur = dossiers_par_id.get(curseur.parent_id)

            fil_ariane = list(reversed(ancetres))

        # À la racine : documents sans dossier.
        # Dans un dossier : uniquement les documents directement rattachés
        # à ce dossier. Les documents des sous-dossiers apparaissent
        # lorsque l'utilisateur ouvre ces sous-dossiers.
        if dossier_courant is None:
            documents = documents_visibles.filter(
                dossier__isnull=True
            )
        else:
            documents = documents_visibles.filter(
                dossier_id=dossier_courant.pk
            )

        documents = documents.select_related(
            "type_document",
            "categorie",
            "service",
            "niveau_confidentialite",
            "dossier",
            "regle_conservation",
        ).order_by("-created_at", "titre")

        sous_dossiers = enfants_par_parent.get(
            dossier_courant.pk if dossier_courant else None,
            [],
        )

        from .api import DocumentSerializer

        return Response({
            "dossier_courant": (
                representer_dossier(dossier_courant)
                if dossier_courant is not None
                else None
            ),
            "fil_ariane": fil_ariane,
            "dossiers": [
                representer_dossier(dossier)
                for dossier in sous_dossiers
            ],
            "documents": DocumentSerializer(documents, many=True).data,
        })


class DossierSuppressionView(APIView):
    """
    Prévisualisation et suppression logique d'un dossier GED.

    Seul le Responsable Juridique peut utiliser cet endpoint.
    Les documents sont conservés, détachés des dossiers supprimés
    et leurs droits hérités sont matérialisés avant le détachement.
    """

    def _exiger_responsable(self, request, public_id, action):
        if roles.RESPONSABLE_JURIDIQUE in roles.roles_de(request.user):
            return

        journaliser(
            AuditLog.Action.REFUS_ACCES,
            utilisateur=request.user,
            objet_type="ged.dossier",
            objet_id=str(public_id),
            request=request,
            resultat=AuditLog.Resultat.REFUS,
            nouvelle_valeur={"action_demandee": action},
        )

        raise PermissionDenied(
            "Seul le Responsable Juridique est autorisé à supprimer un dossier GED."
        )

    def _charger_contenu(self, request, public_id, verrouiller=False):
        services_autorises = services_accessibles(request.user)

        racine_qs = Dossier.objects.filter(
            public_id=public_id,
            service_id__in=services_autorises,
        ).exclude(etat=Dossier.Etat.SUPPRIME_LOGIQUE)

        if verrouiller:
            racine_qs = racine_qs.select_for_update()

        racine = racine_qs.first()

        if racine is None:
            raise NotFound("Dossier introuvable ou inaccessible.")

        dossiers_qs = Dossier.objects.filter(
            chemin__startswith=racine.chemin
        ).order_by("pk")

        if verrouiller:
            dossiers_qs = dossiers_qs.select_for_update()

        dossiers = list(dossiers_qs)

        # Aucun dossier d'un autre périmètre de service ne doit être
        # supprimé partiellement ou indirectement.
        if (
            not dossiers
            or any(dossier.service_id not in services_autorises for dossier in dossiers)
        ):
            raise NotFound("Dossier introuvable ou inaccessible.")

        identifiants_dossiers = [dossier.pk for dossier in dossiers]

        documents_qs = Document.objects.filter(
            dossier_id__in=identifiants_dossiers
        ).order_by("pk")

        if verrouiller:
            documents_qs = documents_qs.select_for_update()

        documents = list(documents_qs)

        return racine, dossiers, documents

    @staticmethod
    def _empreinte(dossiers, documents):
        """
        Empreinte du contenu du sous-arbre.
        Elle permet de détecter un changement entre l'aperçu et la confirmation.
        """
        elements = [
            f"D:{dossier.public_id}"
            for dossier in dossiers
        ]
        elements.extend(
            f"F:{document.public_id}"
            for document in documents
        )

        contenu = "\n".join(sorted(elements)).encode("utf-8")
        return hashlib.sha256(contenu).hexdigest()

    @staticmethod
    def _date_expiration_maximale(date_a, date_b):
        # Une date nulle correspond à un droit sans expiration.
        if date_a is None or date_b is None:
            return None
        return max(date_a, date_b)

    def _materialiser_droits_herites(self, dossiers, documents, instant):
        """
        Conserve les autorisations héritées avant le détachement des documents.

        Pour chaque document, les droits hérités de tous ses dossiers
        ancêtres sont reportés sur le document lui-même.
        Les droits directs existants ne sont jamais supprimés.
        """

        if not documents:
            return

        dossiers_par_id = {
            dossier.pk: dossier
            for dossier in dossiers
        }

        droits_herites = list(
            DroitAcces.objects.filter(
                dossier__isnull=False,
                herite=True,
            )
            .filter(
                Q(date_expiration__isnull=True)
                | Q(date_expiration__gt=instant)
            )
            .select_related("dossier")
            .order_by("pk")
        )

        identifiants_documents = [
            document.pk
            for document in documents
        ]

        droits_directs = list(
            DroitAcces.objects.select_for_update()
            .filter(document_id__in=identifiants_documents)
            .order_by("pk")
        )

        droits_directs_par_document = {}

        for droit in droits_directs:
            cle = (
                droit.utilisateur_id,
                droit.groupe_id,
                droit.droit,
            )
            droits_directs_par_document.setdefault(
                droit.document_id, {}
            )[cle] = droit

        creations = []
        modifications = []

        for document in documents:
            dossier_document = dossiers_par_id.get(document.dossier_id)

            if dossier_document is None:
                continue

            chemin_document = dossier_document.chemin
            droits_agreges = {}

            # Toutes les autorisations héritées qui s'appliquaient
            # au document avant son détachement sont prises en compte.
            for droit in droits_herites:
                if not chemin_document.startswith(droit.dossier.chemin):
                    continue

                cle = (
                    droit.utilisateur_id,
                    droit.groupe_id,
                    droit.droit,
                )

                if cle not in droits_agreges:
                    droits_agreges[cle] = (
                        droit.date_expiration,
                        droit,
                    )
                    continue

                expiration_precedente, source = droits_agreges[cle]

                expiration = self._date_expiration_maximale(
                    expiration_precedente,
                    droit.date_expiration,
                )

                droits_agreges[cle] = (expiration, source)

            droits_existants = droits_directs_par_document.get(
                document.pk, {}
            )

            for cle, (expiration_heritee, source) in droits_agreges.items():
                droit_direct = droits_existants.get(cle)

                if droit_direct is None:
                    creations.append(
                        DroitAcces(
                            document=document,
                            utilisateur_id=source.utilisateur_id,
                            groupe_id=source.groupe_id,
                            droit=source.droit,
                            herite=False,
                            date_expiration=expiration_heritee,
                            accorde_par_id=source.accorde_par_id,
                        )
                    )
                    continue

                nouvelle_expiration = self._date_expiration_maximale(
                    droit_direct.date_expiration,
                    expiration_heritee,
                )

                changement = False

                if nouvelle_expiration != droit_direct.date_expiration:
                    droit_direct.date_expiration = nouvelle_expiration
                    changement = True

                if (
                    droit_direct.accorde_par_id is None
                    and source.accorde_par_id is not None
                ):
                    droit_direct.accorde_par_id = source.accorde_par_id
                    changement = True

                if changement:
                    modifications.append(droit_direct)

        if creations:
            DroitAcces.objects.bulk_create(creations)

        if modifications:
            DroitAcces.objects.bulk_update(
                modifications,
                ["date_expiration", "accorde_par"],
            )

    def get(self, request, public_id):
        self._exiger_responsable(
            request,
            public_id,
            "PREVISUALISER_SUPPRESSION_DOSSIER",
        )

        racine, dossiers, documents = self._charger_contenu(
            request,
            public_id,
        )

        return Response({
            "public_id": str(racine.public_id),
            "nom": racine.nom,
            "nombre_sous_dossiers": max(0, len(dossiers) - 1),
            "nombre_documents": len(documents),
            "empreinte": self._empreinte(dossiers, documents),
        })

    def delete(self, request, public_id):
        self._exiger_responsable(
            request,
            public_id,
            "SUPPRESSION_LOGIQUE_DOSSIER",
        )

        empreinte_attendue = request.data.get("empreinte")

        if (
            not isinstance(empreinte_attendue, str)
            or len(empreinte_attendue) != 64
        ):
            return Response(
                {"detail": "La confirmation du contenu du dossier est invalide."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            racine, dossiers, documents = self._charger_contenu(
                request,
                public_id,
                verrouiller=True,
            )

            empreinte_actuelle = self._empreinte(dossiers, documents)

            # Le contenu a changé depuis la prévisualisation :
            # aucune opération n'est effectuée.
            if empreinte_actuelle != empreinte_attendue:
                return Response(
                    {
                        "detail": (
                            "Le contenu du dossier a changé depuis l'ouverture "
                            "de la confirmation. Actualisez le contenu et "
                            "vérifiez à nouveau les éléments concernés."
                        )
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            instant = timezone.now()

            nombre_sous_dossiers = max(0, len(dossiers) - 1)
            nombre_documents = len(documents)

            # Étape 1 : conserver les droits hérités avant de retirer
            # la relation entre le document et son dossier.
            self._materialiser_droits_herites(
                dossiers,
                documents,
                instant,
            )

            # Étape 2 : détacher les documents.
            # Aucun Document, fichier, version ou cycle documentaire
            # n'est supprimé ni modifié autrement.
            if documents:
                Document.objects.filter(
                    pk__in=[document.pk for document in documents]
                ).update(
                    dossier=None,
                    updated_at=instant,
                )

            # Étape 3 : suppression logique de tous les dossiers
            # du sous-arbre, sans suppression physique.
            Dossier.objects.filter(
                pk__in=[dossier.pk for dossier in dossiers]
            ).update(
                etat=Dossier.Etat.SUPPRIME_LOGIQUE,
                updated_at=instant,
            )

            # Étape 4 : journal d'audit dans la même transaction.
            journaliser(
                AuditLog.Action.SUPPRESSION_LOGIQUE,
                utilisateur=request.user,
                objet_type="ged.dossier",
                objet_id=str(racine.public_id),
                request=request,
                ancienne_valeur={
                    "nom": racine.nom,
                    "etat": racine.etat,
                    "nombre_sous_dossiers": nombre_sous_dossiers,
                    "nombre_documents": nombre_documents,
                },
                nouvelle_valeur={
                    "etat": Dossier.Etat.SUPPRIME_LOGIQUE,
                    "nombre_sous_dossiers_supprimes": nombre_sous_dossiers,
                    "nombre_documents_conserves": nombre_documents,
                    "documents_detaches": True,
                    "suppression_physique": False,
                },
            )

        return Response({
            "detail": (
                "Le dossier et ses sous-dossiers ont été supprimés "
                "logiquement. Les documents ont été conservés et détachés."
            ),
            "nombre_sous_dossiers": nombre_sous_dossiers,
            "nombre_documents_conserves": nombre_documents,
        })



class ReglesConservationView(APIView):
    """Liste les règles actives pour les utilisateurs autorisés de la GED."""

    def get(self, request):
        if not (roles.roles_de(request.user) & services.ROLES_CONTENU):
            journaliser(
                AuditLog.Action.REFUS_ACCES,
                utilisateur=request.user,
                objet_type="ged.regles_conservation",
                request=request,
                resultat=AuditLog.Resultat.REFUS,
                nouvelle_valeur={"action_demandee": "CONSULTER_REGLES_CONSERVATION"},
            )
            raise PermissionDenied("Accès refusé aux règles de conservation.")

        regles = RegleConservation.objects.filter(actif=True).order_by("libelle")
        reponse = Response(
            [
                {
                    "code": r.code,
                    "libelle": r.libelle,
                    "duree_mois": r.duree_mois,
                    "sort_final": r.sort_final,
                }
                for r in regles
            ]
        )
        reponse["Cache-Control"] = "private, no-store"
        return reponse
