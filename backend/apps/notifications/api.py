"""API des notifications : chaque utilisateur ne voit et ne modifie que les siennes."""

from django.shortcuts import get_object_or_404
from rest_framework import generics, serializers
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .models import Notification


class SansCache:
    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response


class NotificationSerializer(serializers.ModelSerializer):
    type_libelle = serializers.CharField(source="get_type_display", read_only=True)
    lien = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = ["id", "type", "type_libelle", "message", "lue", "lue_le", "created_at", "lien"]
        read_only_fields = fields

    def get_lien(self, notification):
        return services.lien_interne(notification) or None


class PaginationNotifications(PageNumberPagination):
    page_size = 20
    page_size_query_param = "taille"
    max_page_size = 50


class ListeView(SansCache, generics.ListAPIView):
    serializer_class = NotificationSerializer
    pagination_class = PaginationNotifications

    def get_queryset(self):
        notifications = Notification.objects.filter(destinataire=self.request.user)
        if self.request.query_params.get("lue") == "false":
            notifications = notifications.filter(lue=False)
        return notifications


class CompteurView(SansCache, APIView):
    def get(self, request):
        return Response({"non_lues": services.non_lues(request.user).count()})


class LireView(SansCache, APIView):
    def post(self, request, pk):
        # Filtrée par destinataire : la notification d'un autre utilisateur répond 404.
        notification = get_object_or_404(Notification.objects.filter(destinataire=request.user), pk=pk)
        services.marquer_comme_lue(notification)
        return Response(
            {
                "notification": NotificationSerializer(notification).data,
                "non_lues": services.non_lues(request.user).count(),
            }
        )


class ToutLireView(SansCache, APIView):
    def post(self, request):
        marquees = services.marquer_toutes_lues(request.user)
        return Response({"marquees": marquees, "non_lues": services.non_lues(request.user).count()})
