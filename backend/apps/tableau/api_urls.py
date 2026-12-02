from django.urls import path

from . import api

urlpatterns = [
    path("tableau-de-bord/", api.TableauDeBordView.as_view(), name="api-tableau-de-bord"),
    path("options-depot/", api.OptionsDepotView.as_view(), name="api-options-depot"),
]

# R?f?rentiels utilis?s par les formulaires internes.
from django.urls import path as _path_referentiels
from .api_referentiels import ReferentielsView as _ReferentielsView

urlpatterns += [
    _path_referentiels(
        "referentiels/",
        _ReferentielsView.as_view(),
        name="api-referentiels",
    ),
]
