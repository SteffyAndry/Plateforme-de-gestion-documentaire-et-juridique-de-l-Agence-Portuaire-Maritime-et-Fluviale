from django.contrib.auth import authenticate, login, logout
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import double_mdp, mfa, roles
from .verrouillage import est_verrouille


class ConnexionSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)


def profil(utilisateur):
    return {
        "username": utilisateur.get_username(),
        "nom": utilisateur.get_full_name(),
        "email": utilisateur.email,
        "service": utilisateur.service.libelle if utilisateur.service_id else None,
        "roles": sorted(roles.roles_de(utilisateur)),
        "photo_url": f"/api/auth/photo/{utilisateur.pk}/" if utilisateur.photo_profil else None,
    }


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(APIView):
    """Dépose le cookie CSRF. Le frontend le lit puis l'envoie dans l'en-tête X-CSRFToken."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"detail": "Cookie CSRF défini."})


@method_decorator(csrf_protect, name="dispatch")
class ConnexionView(APIView):
    """Connexion par session. Le jeton CSRF est exigé même pour un visiteur non connecté."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        serializer = ConnexionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        username = serializer.validated_data["username"]
        mot_de_passe = serializer.validated_data["password"]

        if est_verrouille(username):
            return Response(
                {"detail": "Trop de tentatives échouées. Réessayez plus tard."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        utilisateur = authenticate(request, username=username, password=mot_de_passe)
        if utilisateur is None:
            return Response(
                {"detail": "Identifiants invalides."}, status=status.HTTP_401_UNAUTHORIZED
            )
        if double_mdp.est_exige(utilisateur):
            return Response(
                double_mdp.demarrer_second_facteur(request, utilisateur)
            )

        if mfa.est_exige(utilisateur):
            return Response(mfa.demarrer_second_facteur(request, utilisateur))

        # Éviter qu'un marqueur d'une ancienne session soit réutilisé
        # lorsqu'un utilisateur se reconnecte avec un autre rôle.
        request.session.pop("double_mdp_ok", None)
        request.session.pop("mfa_ok", None)

        login(request, utilisateur)
        return Response(profil(utilisateur))


class DeconnexionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MoiView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(profil(request.user))
