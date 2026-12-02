from django.urls import path

from . import api, api_navigation, api_public

urlpatterns = [
    path("recherche/", api.RecherchePubliqueView.as_view(), name="api-public-recherche"),
    path(
        "categories/",
        api_navigation.CategoriesPubliquesView.as_view(),
        name="api-public-categories",
    ),
    path("recents/", api_navigation.RecentsPublicsView.as_view(), name="api-public-recents"),
    path("dossiers/", api_navigation.DossiersPublicsView.as_view(), name="api-public-dossiers"),
    path(
        "documents/<uuid:public_id>/",
        api_public.FichePubliqueView.as_view(),
        name="api-public-document",
    ),
    path(
        "documents/<uuid:public_id>/fichier/",
        api_public.TelechargementPublicView.as_view(),
        name="api-public-fichier",
    ),
    path(
        "documents/<uuid:public_id>/consulter/",
        api_public.ConsultationPubliqueView.as_view(),
        name="api-public-consulter",
    ),
]
