from django.urls import path

from . import api_admin, api_photo

urlpatterns = [
    path("utilisateurs/", api_admin.ListeView.as_view(), name="api-admin-utilisateurs"),
    path("utilisateurs/options/", api_admin.OptionsView.as_view(), name="api-admin-options"),
    path(
        "utilisateurs/<int:pk>/supprimer/",
        api_admin.SupprimerView.as_view(),
        name="api-admin-supprimer",
    ),
    path("utilisateurs/<int:pk>/", api_admin.DetailView.as_view(), name="api-admin-utilisateur"),
    path("utilisateurs/<int:pk>/roles/", api_admin.RolesView.as_view(), name="api-admin-roles"),
    path(
        "utilisateurs/<int:pk>/desactiver/",
        api_admin.DesactiverView.as_view(),
        name="api-admin-desactiver",
    ),
    path(
        "utilisateurs/<int:pk>/reactiver/",
        api_admin.ReactiverView.as_view(),
        name="api-admin-reactiver",
    ),
    path(
        "utilisateurs/<int:pk>/deverrouiller/",
        api_admin.DeverrouillerView.as_view(),
        name="api-admin-deverrouiller",
    ),
    path("utilisateurs/<int:pk>/lien/", api_admin.LienView.as_view(), name="api-admin-lien"),
    path("utilisateurs/<int:pk>/photo/", api_photo.PhotoAdministrationView.as_view(), name="api-admin-photo"),
]
