import logging

from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404

from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import AuditLog
from apps.audit.services import journaliser

from . import administration, photos, roles

logger = logging.getLogger(__name__)
Utilisateur = get_user_model()


def url_photo(utilisateur):
    if not utilisateur.photo_profil:
        return None
    return f"/api/auth/photo/{utilisateur.pk}/"


def _supprimer_ancienne_photo(chemin):
    if not chemin:
        return

    try:
        photos.supprimer_photo(chemin)
    except OSError:
        logger.exception("Impossible de supprimer une ancienne photo de profil.")


def _remplacer_photo(request, cible, fichier):
    """
    Enregistre une nouvelle photo, met à jour le compte et journalise
    le changement. L'ancienne photo est supprimée après validation DB.
    """

    try:
        nouveau_chemin = photos.enregistrer_photo(fichier)
    except photos.PhotoProfilInvalide as erreur:
        return Response(
            {"photo": [str(erreur)]},
            status=status.HTTP_400_BAD_REQUEST,
        )

    ancien_chemin = cible.photo_profil

    try:
        with transaction.atomic():
            cible.photo_profil = nouveau_chemin
            cible.save(update_fields=["photo_profil"])

            journaliser(
                AuditLog.Action.MODIFICATION,
                utilisateur=request.user,
                objet=cible,
                request=request,
                ancienne_valeur={"photo_profil": bool(ancien_chemin)},
                nouvelle_valeur={"photo_profil": True},
            )

            if ancien_chemin:
                transaction.on_commit(
                    lambda: _supprimer_ancienne_photo(ancien_chemin)
                )

    except Exception:
        # La transaction a échoué : on retire le nouveau fichier.
        _supprimer_ancienne_photo(nouveau_chemin)
        raise

    return Response(
        {
            "detail": "Photo de profil enregistrée.",
            "photo_url": url_photo(cible),
        },
        status=status.HTTP_200_OK,
    )


class MaPhotoView(APIView):
    """L'utilisateur connecté gère uniquement sa propre photo."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        fichier = request.FILES.get("photo")

        if fichier is None:
            return Response(
                {"photo": ["Sélectionnez une image."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return _remplacer_photo(request, request.user, fichier)

    def delete(self, request):
        cible = request.user
        ancien_chemin = cible.photo_profil

        if not ancien_chemin:
            return Response(
                {
                    "detail": "Aucune photo à supprimer.",
                    "photo_url": None,
                },
                status=status.HTTP_200_OK,
            )

        with transaction.atomic():
            cible.photo_profil = ""
            cible.save(update_fields=["photo_profil"])

            journaliser(
                AuditLog.Action.MODIFICATION,
                utilisateur=request.user,
                objet=cible,
                request=request,
                ancienne_valeur={"photo_profil": True},
                nouvelle_valeur={"photo_profil": False},
            )

            transaction.on_commit(
                lambda: _supprimer_ancienne_photo(ancien_chemin)
            )

        return Response(
            {
                "detail": "Photo de profil supprimée.",
                "photo_url": None,
            },
            status=status.HTTP_200_OK,
        )


class PhotoUtilisateurView(APIView):
    """
    Consultation privée d'une photo.

    Accès autorisé au propriétaire, à l'administrateur applicatif
    et au superutilisateur.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        cible = get_object_or_404(Utilisateur, pk=pk)

        est_proprietaire = request.user.pk == cible.pk
        est_administrateur = (
            request.user.is_superuser
            or roles.ADMIN_APPLICATIF in roles.roles_de(request.user)
        )

        if not est_proprietaire and not est_administrateur:
            raise Http404

        chemin = photos.chemin_photo(cible.photo_profil)

        if chemin is None:
            raise Http404

        extension = chemin.suffix.lower()
        type_contenu = (
            "image/jpeg" if extension == ".jpg" else "image/png"
        )

        # Les photos sont limitees a 5 Mo : lecture bornee en memoire.
        # Le fichier est ferme avant le retour de la reponse HTTP.
        try:
            if chemin.stat().st_size > photos.TAILLE_MAX_OCTETS:
                raise Http404

            with chemin.open("rb") as fichier:
                contenu = fichier.read()
        except OSError:
            raise Http404

        reponse = HttpResponse(
            contenu,
            content_type=type_contenu,
        )
        reponse["Content-Disposition"] = (
            f'inline; filename="photo-profil{extension}"'
        )
        reponse["Cache-Control"] = "private, no-store"
        reponse["X-Content-Type-Options"] = "nosniff"

        return reponse


class PhotoAdministrationView(APIView):
    """Téléversement d'une photo pour un compte gérable."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        administration.exiger_administrateur(request.user, request)

        cible = get_object_or_404(Utilisateur, pk=pk)

        if not administration.est_gerable(cible):
            raise Http404

        fichier = request.FILES.get("photo")

        if fichier is None:
            return Response(
                {"photo": ["Sélectionnez une image."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return _remplacer_photo(request, cible, fichier)
