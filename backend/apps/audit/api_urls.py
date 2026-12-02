from django.urls import path

from . import api

urlpatterns = [
    path("", api.ListeView.as_view(), name="api-audit"),
    path("options/", api.OptionsView.as_view(), name="api-audit-options"),
    path("export/", api.ExportView.as_view(), name="api-audit-export"),
    path("verifier/", api.VerifierView.as_view(), name="api-audit-verifier"),
    path("<int:rang>/", api.DetailView.as_view(), name="api-audit-detail"),
]
