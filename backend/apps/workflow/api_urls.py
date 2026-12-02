from django.urls import path

from . import api

urlpatterns = [
    path("<uuid:public_id>/workflow/", api.EtatWorkflowView.as_view(), name="api-workflow"),
    path(
        "<uuid:public_id>/workflow/<str:code>/",
        api.ActionWorkflowView.as_view(),
        name="api-workflow-action",
    ),
    path("<uuid:public_id>/juridique/", api.FicheJuridiqueView.as_view(), name="api-fiche-juridique"),
]
