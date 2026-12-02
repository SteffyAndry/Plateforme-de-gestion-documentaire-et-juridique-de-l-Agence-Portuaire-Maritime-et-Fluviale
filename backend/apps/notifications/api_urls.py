from django.urls import path

from . import api

urlpatterns = [
    path("", api.ListeView.as_view(), name="api-notifications"),
    path("compteur/", api.CompteurView.as_view(), name="api-notifications-compteur"),
    path("tout-lire/", api.ToutLireView.as_view(), name="api-notifications-tout-lire"),
    path("<int:pk>/lue/", api.LireView.as_view(), name="api-notification-lue"),
]
