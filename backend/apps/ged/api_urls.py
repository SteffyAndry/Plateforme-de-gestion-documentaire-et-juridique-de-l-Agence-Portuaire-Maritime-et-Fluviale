from django.urls import path

from . import api, api_ocr, api_dossiers

urlpatterns = [
    path(
        "dossiers/explorateur/",
        api_dossiers.DossierExplorateurView.as_view(),
        name="api-dossiers-explorateur",
    ),
    path(
        "dossiers/<uuid:public_id>/suppression/",
        api_dossiers.DossierSuppressionView.as_view(),
        name="api-dossier-suppression",
    ),
    path("dossiers/", api_dossiers.DossierListCreateView.as_view(), name="api-dossiers"),
    path(
        "regles-conservation/",
        api_dossiers.ReglesConservationView.as_view(),
        name="api-regles-conservation",
    ),
    path("", api.DocumentListView.as_view(), name="api-documents"),
    path("<uuid:public_id>/", api.DocumentDetailView.as_view(), name="api-document"),
    path(
        "<uuid:public_id>/suppression-definitive/",
        api.SuppressionDefinitiveView.as_view(),
        name="api-document-suppression-definitive",
    ),
    path("<uuid:public_id>/ocr/", api_ocr.EtatOcrDocumentView.as_view(), name="api-document-ocr"),
    path("<uuid:public_id>/versions/", api.VersionListView.as_view(), name="api-document-versions"),
    path("<uuid:public_id>/fichier/", api.TelechargementView.as_view(), name="api-document-fichier"),
    path("<uuid:public_id>/consulter/", api.ConsultationView.as_view(), name="api-document-consulter"),
    path(
        "<uuid:public_id>/versions/<int:numero>/fichier/",
        api.TelechargementView.as_view(),
        name="api-document-version-fichier",
    ),
    path(
        "<uuid:public_id>/versions/<int:numero>/consulter/",
        api.ConsultationView.as_view(),
        name="api-document-version-consulter",
    ),
]
