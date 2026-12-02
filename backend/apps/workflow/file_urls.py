from django.urls import path

from . import api

urlpatterns = [
    path("a-traiter/", api.FileATraiterView.as_view(), name="api-a-traiter"),
]
