"""API du second facteur (TOTP) : activation, vérification, annulation (CDC §22)."""

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit.models import AuditLog
from apps.audit.services import journaliser

from . import mfa
from .api import profil
from .verrouillage import est_verrouille

EXPIRE = {"detail": "La vérification a expiré : reconnectez-vous."}
VERROUILLE = {"detail": "Trop de tentatives échouées. Réessayez plus tard."}


class CodeSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=12)


class VerificationSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=12, required=False)
    code_secours = serializers.CharField(max_length=24, required=False)

    def validate(self, donnees):
        if bool(donnees.get("code")) == bool(donnees.get("code_secours")):
            raise serializers.ValidationError("Fournissez un code ou un code de secours.")
        return donnees


def _echec(request, utilisateur, methode):
    """Un échec compte dans le verrouillage existant (ECHEC_CONNEXION, CDC §22)."""
    journaliser(
        AuditLog.Action.ECHEC_CONNEXION,
        utilisateur=utilisateur,
        request=request,
        resultat=AuditLog.Resultat.ECHEC,
        nouvelle_valeur={"mfa": "echec", "methode": methode},
    )


@method_decorator(csrf_protect, name="dispatch")
class BaseSecondFacteurView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"


class ActivationView(BaseSecondFacteurView):
    def post(self, request):
        utilisateur = mfa.utilisateur_en_attente(request)
        if utilisateur is None:
            return Response(EXPIRE, status=status.HTTP_410_GONE)
        try:
            return Response(mfa.preparer_activation(utilisateur))
        except mfa.ErreurMfa as erreur:
            return Response({"detail": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)


class ActivationConfirmerView(BaseSecondFacteurView):
    def post(self, request):
        utilisateur = mfa.utilisateur_en_attente(request)
        if utilisateur is None:
            return Response(EXPIRE, status=status.HTTP_410_GONE)
        if est_verrouille(utilisateur.get_username()):
            return Response(VERROUILLE, status=status.HTTP_429_TOO_MANY_REQUESTS)
        entree = CodeSerializer(data=request.data)
        entree.is_valid(raise_exception=True)
        try:
            codes = mfa.confirmer_activation(
                utilisateur, entree.validated_data["code"], request=request
            )
        except mfa.CodeInvalide:
            _echec(request, utilisateur, "activation")
            return Response({"detail": "Code incorrect."}, status=status.HTTP_401_UNAUTHORIZED)
        except mfa.ErreurMfa as erreur:
            return Response({"detail": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)
        mfa.terminer_connexion(request, utilisateur)
        return Response(
            {"profil": profil(utilisateur), "codes_secours": codes, "codes_secours_restants": None}
        )


class VerifierView(BaseSecondFacteurView):
    def post(self, request):
        utilisateur = mfa.utilisateur_en_attente(request)
        if utilisateur is None:
            return Response(EXPIRE, status=status.HTTP_410_GONE)
        if est_verrouille(utilisateur.get_username()):
            return Response(VERROUILLE, status=status.HTTP_429_TOO_MANY_REQUESTS)
        entree = VerificationSerializer(data=request.data)
        entree.is_valid(raise_exception=True)
        donnees = entree.validated_data
        if donnees.get("code"):
            methode = "totp"
            valide = mfa.verifier_code(utilisateur, donnees["code"])
        else:
            methode = "code_secours"
            valide = mfa.utiliser_code_secours(utilisateur, donnees["code_secours"])
        if not valide:
            _echec(request, utilisateur, methode)
            return Response({"detail": "Code incorrect."}, status=status.HTTP_401_UNAUTHORIZED)
        journaliser(
            AuditLog.Action.MODIFICATION,
            utilisateur=utilisateur,
            objet=mfa.appareil_confirme(utilisateur),
            request=request,
            nouvelle_valeur={"mfa": "verification_reussie", "methode": methode},
        )
        restants = mfa.codes_restants(utilisateur) if methode == "code_secours" else None
        mfa.terminer_connexion(request, utilisateur)
        return Response({"profil": profil(utilisateur), "codes_secours_restants": restants})


class AnnulerView(BaseSecondFacteurView):
    def post(self, request):
        request.session.pop(mfa.CLE_SESSION, None)
        return Response(status=status.HTTP_204_NO_CONTENT)