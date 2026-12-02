"""API d'administration des référentiels (cahier des charges §31)."""

from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import administration
from .administration import ErreurAdministration


def _sans_cache(reponse):
    reponse["Cache-Control"] = "private, no-store"
    return reponse


def _erreur(erreur):
    return Response({"detail": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)


def _rubrique(slug):
    rubrique = administration.PAR_SLUG.get(slug)
    if rubrique is None:
        raise Http404
    return rubrique


class IndexView(APIView):
    def get(self, request):
        administration.exiger_lecture(request)
        return _sans_cache(
            Response(
                {
                    "rubriques": [
                        administration.resume(r, request.user) for r in administration.RUBRIQUES
                    ]
                }
            )
        )


class RubriqueView(APIView):
    def get(self, request, rubrique):
        rub = _rubrique(rubrique)
        administration.exiger_lecture(request, rub)
        return _sans_cache(
            Response(
                {
                    "rubrique": administration.decrire(rub, request.user),
                    "elements": administration.lister(rub),
                }
            )
        )

    def post(self, request, rubrique):
        rub = _rubrique(rubrique)
        administration.exiger_ecriture(request, rub, "CREER_REFERENTIEL")
        try:
            if not rub.creation:
                raise ErreurAdministration("Ce référentiel ne permet pas de créer d'élément.")
            donnees = administration.valider(rub, request.data)
            instance = administration.creer(request.user, rub, donnees, request=request)
        except ErreurAdministration as erreur:
            return _erreur(erreur)
        return _sans_cache(
            Response(administration.representer_un(rub, instance), status=status.HTTP_201_CREATED)
        )


class ElementView(APIView):
    def patch(self, request, rubrique, pk):
        rub = _rubrique(rubrique)
        administration.exiger_ecriture(request, rub, "MODIFIER_REFERENTIEL")
        instance = get_object_or_404(rub.modele, pk=pk)
        try:
            donnees = administration.valider(rub, request.data, instance)
            administration.modifier(request.user, rub, instance, donnees, request=request)
        except ErreurAdministration as erreur:
            return _erreur(erreur)
        instance.refresh_from_db()
        return _sans_cache(Response(administration.representer_un(rub, instance)))


class ActivationView(APIView):
    actif = None  # fixé dans les URL : False = désactiver, True = réactiver

    def post(self, request, rubrique, pk):
        rub = _rubrique(rubrique)
        administration.exiger_ecriture(
            request, rub, "REACTIVER_REFERENTIEL" if self.actif else "DESACTIVER_REFERENTIEL"
        )
        instance = get_object_or_404(rub.modele, pk=pk)
        try:
            administration.changer_activation(
                request.user, rub, instance, self.actif, request=request
            )
        except ErreurAdministration as erreur:
            return _erreur(erreur)
        instance.refresh_from_db()
        return _sans_cache(Response(administration.representer_un(rub, instance)))