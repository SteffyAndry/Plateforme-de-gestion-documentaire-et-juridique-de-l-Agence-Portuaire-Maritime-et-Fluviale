from django.core.exceptions import ValidationError
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect

from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit.models import AuditLog
from apps.audit.services import journaliser

from . import double_mdp, roles
from .api import profil
from .verrouillage import est_verrouille

EXPIRE = {
    "detail": "La vérification a expiré : reconnectez-vous."
}
VERROUILLE = {
    "detail": "Trop de tentatives échouées. Réessayez plus tard."
}


class ConfigurationSerializer(serializers.Serializer):
    nouveau = serializers.CharField(
        max_length=12,
        trim_whitespace=False,
        write_only=True,
    )
    confirmation = serializers.CharField(
        max_length=12,
        trim_whitespace=False,
        write_only=True,
    )

    def validate(self, donnees):
        if donnees["nouveau"] != donnees["confirmation"]:
            raise serializers.ValidationError({
                "confirmation": "Les deux mots de passe ne sont pas identiques."
            })
        return donnees


class VerificationSerializer(serializers.Serializer):
    password = serializers.CharField(
        max_length=128,
        trim_whitespace=False,
        write_only=True,
    )


class ChangementSecondaireSerializer(serializers.Serializer):
    actuel = serializers.CharField(
        max_length=128,
        trim_whitespace=False,
        write_only=True,
    )
    nouveau = serializers.CharField(
        max_length=12,
        trim_whitespace=False,
        write_only=True,
    )
    confirmation = serializers.CharField(
        max_length=12,
        trim_whitespace=False,
        write_only=True,
    )

    def validate(self, donnees):
        if donnees["nouveau"] != donnees["confirmation"]:
            raise serializers.ValidationError({
                "confirmation": "Les deux mots de passe ne sont pas identiques."
            })
        return donnees


def _echec(request, utilisateur):
    # Le mot de passe lui-même n'est jamais journalisé.
    journaliser(
        AuditLog.Action.ECHEC_CONNEXION,
        utilisateur=utilisateur,
        request=request,
        resultat=AuditLog.Resultat.ECHEC,
        nouvelle_valeur={"double_mdp": "echec"},
    )


@method_decorator(csrf_protect, name="dispatch")
class BaseDoubleMotDePasseView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"


class ConfigurerView(BaseDoubleMotDePasseView):
    def post(self, request):
        utilisateur = double_mdp.utilisateur_en_attente(request)

        if utilisateur is None:
            return Response(EXPIRE, status=status.HTTP_410_GONE)

        if est_verrouille(utilisateur.get_username()):
            return Response(
                VERROUILLE,
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        entree = ConfigurationSerializer(data=request.data)
        entree.is_valid(raise_exception=True)

        if double_mdp.mot_de_passe_configure(utilisateur):
            return Response(
                {"detail": "Le mot de passe secondaire est déjà configuré."},
                status=status.HTTP_409_CONFLICT,
            )

        try:
            double_mdp.configurer(
                utilisateur,
                entree.validated_data["nouveau"],
                request=request,
            )
        except ValidationError as erreur:
            if hasattr(erreur, "message_dict"):
                donnees = erreur.message_dict
            else:
                donnees = {"nouveau": erreur.messages}

            return Response(donnees, status=status.HTTP_400_BAD_REQUEST)

        except double_mdp.ErreurDoubleMotDePasse as erreur:
            return Response(
                {"detail": str(erreur)},
                status=status.HTTP_409_CONFLICT,
            )

        double_mdp.terminer_connexion(request, utilisateur)
        return Response(profil(utilisateur))


class VerifierView(BaseDoubleMotDePasseView):
    def post(self, request):
        utilisateur = double_mdp.utilisateur_en_attente(request)

        if utilisateur is None:
            return Response(EXPIRE, status=status.HTTP_410_GONE)

        if est_verrouille(utilisateur.get_username()):
            return Response(
                VERROUILLE,
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        entree = VerificationSerializer(data=request.data)
        entree.is_valid(raise_exception=True)

        if not double_mdp.mot_de_passe_configure(utilisateur):
            return Response(
                {"detail": "Le mot de passe secondaire doit être configuré."},
                status=status.HTTP_409_CONFLICT,
            )

        if not double_mdp.verifier(
            utilisateur,
            entree.validated_data["password"],
        ):
            _echec(request, utilisateur)
            return Response(
                {"detail": "Mot de passe secondaire incorrect."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        journaliser(
            AuditLog.Action.MODIFICATION,
            utilisateur=utilisateur,
            objet=utilisateur,
            request=request,
            nouvelle_valeur={"double_mdp": "verification_reussie"},
        )

        double_mdp.terminer_connexion(request, utilisateur)
        return Response(profil(utilisateur))


class AnnulerView(BaseDoubleMotDePasseView):
    def post(self, request):
        request.session.pop(double_mdp.CLE_SESSION, None)
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(csrf_protect, name="dispatch")
class ChangerMotDePasseSecondaireView(APIView):
    """Modification du second mot de passe par un administrateur connecté."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        utilisateur = request.user

        # Le second mot de passe ne concerne que les deux rôles administrateurs.
        if not (roles.roles_de(utilisateur) & double_mdp.ROLES_EXIGEANT):
            return Response(
                {"detail": "Cette opération est réservée aux administrateurs."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if est_verrouille(utilisateur.get_username()):
            return Response(
                VERROUILLE,
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        entree = ChangementSecondaireSerializer(data=request.data)
        entree.is_valid(raise_exception=True)

        donnees = entree.validated_data

        try:
            resultat = double_mdp.changer(
                utilisateur,
                donnees["actuel"],
                donnees["nouveau"],
                request=request,
            )

        except ValidationError as erreur:
            if hasattr(erreur, "message_dict"):
                erreurs = erreur.message_dict
            else:
                erreurs = {"nouveau": erreur.messages}

            return Response(erreurs, status=status.HTTP_400_BAD_REQUEST)

        except double_mdp.ErreurDoubleMotDePasse as erreur:
            return Response(
                {"detail": str(erreur)},
                status=status.HTTP_409_CONFLICT,
            )

        if not resultat:
            _echec(request, utilisateur)
            return Response(
                {"actuel": ["Le mot de passe secondaire actuel est incorrect."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({"detail": "Mot de passe secondaire modifié."})
