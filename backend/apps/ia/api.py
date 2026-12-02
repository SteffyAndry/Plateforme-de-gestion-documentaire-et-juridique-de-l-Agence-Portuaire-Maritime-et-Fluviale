import logging

from django.http import HttpResponse
from rest_framework import status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import roles

from . import agent, agent_export
from .models import ConversationIA, MessageIA

logger = logging.getLogger(__name__)

LONGUEUR_MAX_MESSAGE = 2000

ROLES_ASSISTANT_IA = frozenset({
    roles.AGENT_APMF,
    roles.AGENT_JURIDIQUE,
    roles.RESPONSABLE_JURIDIQUE,
})


class AccesAssistantIA(BasePermission):
    """Accès réservé aux trois rôles autorisés."""

    message = "L'accès à l'assistant IA n'est pas autorisé pour ce profil."

    def has_permission(self, request, view):
        return bool(roles.roles_de(request.user) & ROLES_ASSISTANT_IA)



def _dernier_contexte(messages):
    """Contexte (portée, terme) de la dernière réponse de l'assistant, pour « exporte-les »."""
    for m in reversed(messages):
        if m.role == MessageIA.ROLE_IA and m.outils_appelés:
            try:
                return dict(m.outils_appelés[-1].get("arguments") or {})
            except Exception:
                return {}
    return {}


class ConversationsListView(APIView):
    permission_classes = [IsAuthenticated, AccesAssistantIA]

    def get(self, request):
        convs = ConversationIA.objects.filter(utilisateur=request.user).order_by("-mise_a_jour_le")[:50]
        return Response([{"public_id": str(c.public_id), "titre": c.titre} for c in convs])

    def post(self, request):
        titre = str(request.data.get("titre") or "Nouvelle conversation")[:255]
        c = ConversationIA.objects.create(utilisateur=request.user, titre=titre)
        return Response({"public_id": str(c.public_id), "titre": c.titre}, status=status.HTTP_201_CREATED)


class ConversationDetailView(APIView):
    permission_classes = [IsAuthenticated, AccesAssistantIA]

    def _conversation(self, request, public_id):
        return ConversationIA.objects.filter(public_id=public_id, utilisateur=request.user).first()

    def get(self, request, public_id):
        conv = self._conversation(request, public_id)
        if conv is None:
            return Response({"detail": "Introuvable"}, status=status.HTTP_404_NOT_FOUND)
        return Response(
            {
                "public_id": str(conv.public_id),
                "titre": conv.titre,
                "messages": [
                    {
                        "role": m.role,
                        "contenu": m.contenu,
                        "outils_appelés": m.outils_appelés,
                        "cree_le": m.cree_le.isoformat(),
                    }
                    for m in conv.messages.all()
                ],
            }
        )

    def post(self, request, public_id):
        conv = self._conversation(request, public_id)
        if conv is None:
            return Response({"detail": "Introuvable"}, status=status.HTTP_404_NOT_FOUND)

        message = str(request.data.get("message") or "").strip()
        if not message:
            return Response({"detail": "Message vide"}, status=status.HTTP_400_BAD_REQUEST)
        if len(message) > LONGUEUR_MAX_MESSAGE:
            return Response({"detail": "Message trop long"}, status=status.HTTP_400_BAD_REQUEST)

        recents = list(conv.messages.order_by("-cree_le")[:20])
        recents.reverse()
        contexte = _dernier_contexte(recents)

        try:
            reponse, appels = agent.repondre(request.user, message, contexte)
        except Exception:
            logger.exception("Erreur interne de l'assistant")
            return Response(
                {"detail": "Erreur interne de l'assistant."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        MessageIA.objects.create(conversation=conv, role=MessageIA.ROLE_USER, contenu=message)
        MessageIA.objects.create(
            conversation=conv,
            role=MessageIA.ROLE_IA,
            contenu=reponse,
            outils_appelés=appels or None,
        )
        if conv.messages.filter(role=MessageIA.ROLE_USER).count() == 1:
            conv.titre = message[:80]
            conv.save(update_fields=["titre", "mise_a_jour_le"])
        else:
            conv.save(update_fields=["mise_a_jour_le"])
        return Response({"reply": reponse, "outils_appelés": appels})


class ConversationDeleteView(APIView):
    permission_classes = [IsAuthenticated, AccesAssistantIA]

    def delete(self, request, public_id):
        ConversationIA.objects.filter(public_id=public_id, utilisateur=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ExportView(APIView):
    """Téléchargement Word / PDF. Paramètre « fmt » (et non « format », réservé par DRF)."""

    permission_classes = [IsAuthenticated, AccesAssistantIA]

    def get(self, request):
        params = request.query_params
        try:
            contenu, nom, mime = agent_export.construire(
                request.user,
                params.get("fmt", ""),
                public_id=params.get("public_id") or None,
                portee=params.get("portee", "tous"),
                terme=params.get("q", ""),
                etape=params.get("etape") or None,
            )
        except ValueError as erreur:
            return Response({"detail": str(erreur)}, status=status.HTTP_404_NOT_FOUND)
        except Exception:
            logger.exception("Erreur pendant la génération de l'export")
            return Response(
                {"detail": "Erreur pendant la génération du fichier."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        reponse = HttpResponse(contenu, content_type=mime)
        reponse["Content-Disposition"] = f'attachment; filename="{nom}"'
        return reponse