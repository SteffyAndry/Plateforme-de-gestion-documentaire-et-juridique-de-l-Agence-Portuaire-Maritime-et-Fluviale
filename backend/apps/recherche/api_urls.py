from django.urls import path

from . import api

urlpatterns = [
    path("", api.RechercheInterneView.as_view(), name="api-recherche"),
]
