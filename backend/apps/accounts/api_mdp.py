"""Mot de passe : définition par lien (public) et gestion du compte par l'utilisateur connecté."""

import logging

from django.conf import settings
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.hashers import check_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit.models import AuditLog
from apps.audit.services import journaliser

from . import administration, roles

logger = logging.getLogger(__name__)
LIEN_INVALIDE = "Lien invalide ou expiré."


class DefinitionSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=100)
    token = serializers.CharField(max_length=100)
    nouveau = serializers.CharField(max_length=12, trim_whitespace=False)


class VerifierLienView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def get(self, request):
        utilisateur = administration.utilisateur_du_lien(
            request.query_params.get("uid", ""), request.query_params.get("token", "")
        )
        if utilisateur is None:
            return Response({"detail": LIEN_INVALIDE}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"username": utilisateur.get_username(), "nom": utilisateur.get_full_name()})


@method_decorator(csrf_protect, name="dispatch")
class DefinirMotDePasseView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        entree = DefinitionSerializer(data=request.data)
        entree.is_valid(raise_exception=True)
        donnees = entree.validated_data
        try:
            administration.definir_mot_de_passe(
                donnees["uid"], donnees["token"], donnees["nouveau"], request=request
            )
        except administration.ErreurAdministration:
            return Response({"detail": LIEN_INVALIDE}, status=status.HTTP_400_BAD_REQUEST)
        except ValidationError as erreur:
            return Response({"nouveau": list(erreur.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"detail": "Mot de passe défini."})


# --------------------------------------------------------------------------- #
# Compte de l'utilisateur connecté
# --------------------------------------------------------------------------- #
class ChangementSerializer(serializers.Serializer):
    ancien = serializers.CharField(max_length=128, trim_whitespace=False)
    nouveau = serializers.CharField(max_length=12, trim_whitespace=False)


def _prevenir_par_email(utilisateur):
    corps = (
        f"Bonjour {utilisateur.first_name or utilisateur.get_username()},\n\n"
        "Le mot de passe de votre compte JDoc APMF vient d'être modifié.\n"
        "Si vous n'êtes pas à l'origine de ce changement, contactez immédiatement l'administrateur.\n\n"
        "-- \nMessage automatique de JDoc APMF."
    )
    try:
        send_mail(
            "[JDoc APMF] Votre mot de passe a été modifié",
            corps,
            settings.DEFAULT_FROM_EMAIL,
            [utilisateur.email],
            fail_silently=False,
        )
    except Exception:  # noqa: BLE001 - l'alerte par e-mail ne doit pas annuler le changement
        logger.exception("E-mail d'alerte non envoyé (utilisateur %s)", utilisateur.pk)


class CompteView(APIView):
    """Informations de l'utilisateur connecté (aucun secret)."""

    def get(self, request):
        u = request.user
        reponse = Response(
            {
                "username": u.get_username(),
                "nom": u.get_full_name(),
                "email": u.email,
                "matricule": u.matricule,
                "photo_url": f"/api/auth/photo/{u.pk}/" if u.photo_profil else None,
                "service": u.service.libelle if u.service_id else None,
                "roles": sorted(roles.roles_de(u)),
                "mot_de_passe_secondaire_configure": bool(
                    getattr(u, "mot_de_passe_secondaire", "")
                ),
                "last_login": u.last_login,
                "date_joined": u.date_joined,
                "mdp_change_le": u.mdp_change_le,
                "date_expiration": (
                    timezone.localtime(u.date_expiration).date().isoformat() if u.date_expiration else None
                ),
            }
        )
        reponse["Cache-Control"] = "private, no-store"
        return reponse


class ChangerMotDePasseView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        entree = ChangementSerializer(data=request.data)
        entree.is_valid(raise_exception=True)
        ancien, nouveau = entree.validated_data["ancien"], entree.validated_data["nouveau"]
        utilisateur = request.user

        if not utilisateur.check_password(ancien):
            journaliser(
                AuditLog.Action.MODIFICATION,
                utilisateur=utilisateur,
                objet=utilisateur,
                request=request,
                resultat=AuditLog.Resultat.ECHEC,
                nouvelle_valeur={"changement_mot_de_passe": "ancien mot de passe incorrect"},
            )
            return Response({"ancien": ["Le mot de passe actuel est incorrect."]}, status=status.HTTP_400_BAD_REQUEST)
        if nouveau == ancien:
            return Response(
                {"nouveau": ["Le nouveau mot de passe doit être différent de l'actuel."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if (
            utilisateur.mot_de_passe_secondaire
            and check_password(nouveau, utilisateur.mot_de_passe_secondaire)
        ):
            return Response(
                {
                    "nouveau": [
                        "Le mot de passe principal doit être différent du mot de passe secondaire."
                    ]
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            validate_password(nouveau, utilisateur)
        except ValidationError as erreur:
            return Response({"nouveau": list(erreur.messages)}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            utilisateur.set_password(nouveau)
            utilisateur.mdp_change_le = timezone.now()
            utilisateur.save(update_fields=["password", "mdp_change_le"])
            journaliser(
                AuditLog.Action.MODIFICATION,
                utilisateur=utilisateur,
                objet=utilisateur,
                request=request,
                nouvelle_valeur={"mot_de_passe_change": True},
            )
            transaction.on_commit(lambda: _prevenir_par_email(utilisateur))
        # La session courante reste valide ; toutes les autres sont fermées (le hachage de session change).
        update_session_auth_hash(request, utilisateur)
        return Response({"detail": "Mot de passe modifié."})
