"""API des tableaux de bord et des listes de choix internes : réservée aux agents connectés."""

from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import roles

from . import options, services


class TableauDeBordView(APIView):
    """Les sections renvoyées dépendent des rôles : moindre privilège (CDC §21)."""

    def get(self, request):
        roles_utilisateur = roles.roles_de(request.user)
        sections = {}
        if roles_utilisateur & services.ROLES_JURIDIQUE:
            sections["juridique"] = services.juridique()
        if roles_utilisateur & services.ROLES_GED:
            sections["ged"] = services.ged(request.user)
        if roles_utilisateur & services.ROLES_TECHNIQUE:
            sections["technique"] = services.technique()
        reponse = Response({
            "roles": sorted(roles_utilisateur),
            "portail_public": services.portail_public(),
            "sections": sections,
        })
        reponse["Cache-Control"] = "private, no-store"
        return reponse


class OptionsDepotView(APIView):
    """Listes de choix du formulaire de dépôt, limitées au périmètre de l'utilisateur."""

    def get(self, request):
        reponse = Response(options.options_depot(request.user))
        reponse["Cache-Control"] = "private, no-store"
        return reponse
