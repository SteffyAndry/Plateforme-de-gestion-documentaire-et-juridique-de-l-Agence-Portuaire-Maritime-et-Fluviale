from django.urls import path

from . import api

urlpatterns = [
    path("<uuid:public_id>/relations/", api.RelationsView.as_view(), name="api-relations"),
    path(
        "<uuid:public_id>/relations/<int:relation_id>/",
        api.RelationDetailView.as_view(),
        name="api-relation",
    ),
    path(
        "<uuid:public_id>/relations/<int:relation_id>/valider/",
        api.ValiderRelationView.as_view(),
        name="api-relation-valider",
    ),
]
