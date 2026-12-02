from django.urls import path

from . import api

urlpatterns = [
    path("textes/", api.TextesView.as_view(), name="api-juridique-textes"),
]
