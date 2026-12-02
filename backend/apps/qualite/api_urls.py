from django.urls import path

from . import api

urlpatterns = [
    path("", api.SyntheseView.as_view(), name="api-qualite"),
    path("<str:code>/", api.AnomalieView.as_view(), name="api-qualite-anomalie"),
]
