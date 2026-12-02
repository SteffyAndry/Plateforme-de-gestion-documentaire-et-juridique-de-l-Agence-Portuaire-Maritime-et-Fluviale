from django.urls import path

from . import api

urlpatterns = [
    path("", api.IndexView.as_view(), name="api-referentiels-index"),
    path("<slug:rubrique>/", api.RubriqueView.as_view(), name="api-referentiels-rubrique"),
    path("<slug:rubrique>/<int:pk>/", api.ElementView.as_view(), name="api-referentiels-element"),
    path(
        "<slug:rubrique>/<int:pk>/desactiver/",
        api.ActivationView.as_view(actif=False),
        name="api-referentiels-desactiver",
    ),
    path(
        "<slug:rubrique>/<int:pk>/reactiver/",
        api.ActivationView.as_view(actif=True),
        name="api-referentiels-reactiver",
    ),
]