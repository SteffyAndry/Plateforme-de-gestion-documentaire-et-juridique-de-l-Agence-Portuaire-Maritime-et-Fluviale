"""Portail public : navigation par catégories et documents récemment publiés (CDC §8.1, §19).

Tout part de documents_publics() : une catégorie n'apparaît que si elle contient (ou si l'une de
ses sous-catégories contient) au moins un document réellement publié.
"""

from collections import defaultdict
from uuid import UUID

from django.db.models import Count, OuterRef, Subquery
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.policy import documents_publics
from apps.publication.models import Publication
from apps.referentiels.models import Categorie

from . import services
from .api import _resultat
from .dossiers_publics import construire_index_dossiers_publics

TAILLE_DEFAUT = 10
TAILLE_MAX = 50


def _arbre():
    comptes = dict(
        documents_publics()
        .filter(categorie__isnull=False)
        .order_by()
        .values_list("categorie_id")
        .annotate(n=Count("pk"))
    )
    categories = list(Categorie.objects.filter(actif=True).order_by("ordre", "libelle"))
    enfants = defaultdict(list)
    for categorie in categories:
        enfants[categorie.parent_id].append(categorie)

    def noeud(categorie, vus):
        if categorie.pk in vus:  # protection contre une boucle de parenté
            return None
        vus = vus | {categorie.pk}
        fils = [n for n in (noeud(e, vus) for e in enfants.get(categorie.pk, [])) if n]
        total = comptes.get(categorie.pk, 0) + sum(f["nombre"] for f in fils)
        if not total:
            return None
        return {
            "code": categorie.code,
            "libelle": categorie.libelle,
            "nombre": total,
            "enfants": fils,
        }

    racines = (noeud(c, frozenset()) for c in enfants.get(None, []))
    return [n for n in racines if n]


class CategoriesPubliquesView(APIView):
    """Arbre des catégories avec le nombre de documents publiés (sans compte)."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(_arbre())


def _ligne_dossier_public(dossier, index):
    if dossier is None:
        return None
    return {
        "public_id": str(dossier["public_id"]),
        "nom": dossier["nom"],
        "nombre": index["comptes"].get(dossier["pk"], 0),
    }


# JDOC_EXPLORATEUR_DOSSIERS_PUBLICS_V1
class DossiersPublicsView(APIView):
    """Explorateur public : dossiers et documents réellement publiés."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        index = construire_index_dossiers_publics()

        brut = (request.query_params.get("dossier") or "").strip()
        courant = None

        if brut:
            try:
                identifiant = str(UUID(brut))
            except (ValueError, TypeError, AttributeError):
                raise ValidationError(
                    {"dossier": "Identifiant de dossier invalide."}
                )

            courant = index["par_public_id"].get(identifiant)
            if courant is None:
                raise NotFound(
                    "Dossier introuvable ou non accessible publiquement."
                )

        parent_id = courant["pk"] if courant else None

        enfants = [
            dossier
            for pk, dossier in index["par_pk"].items()
            if pk in index["visibles"] and dossier["parent_id"] == parent_id
        ]
        enfants.sort(key=lambda d: d["nom"].casefold())

        base_documents = documents_publics()
        if courant is None:
            base_documents = base_documents.filter(dossier__isnull=True)
        else:
            base_documents = base_documents.filter(dossier_id=courant["pk"])

        documents = services.rechercher(base_documents, {}, public=True)

        fil = []
        if courant:
            chaine = index["chaines"].get(courant["pk"], ())
            fil = [
                _ligne_dossier_public(index["par_pk"][pk], index)
                for pk in reversed(chaine)
            ]

        reponse = Response({
            "dossier_courant": _ligne_dossier_public(courant, index),
            "breadcrumbs": fil,
            "dossiers": [
                _ligne_dossier_public(dossier, index)
                for dossier in enfants
            ],
            "documents": [
                _resultat(document, "", True)
                for document in documents
            ],
        })
        reponse["Cache-Control"] = "no-store"
        return reponse


class RecentsPublicsView(APIView):
    """Documents publiés les plus récemment (sans compte)."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        brut = request.query_params.get("taille", str(TAILLE_DEFAUT))
        if not brut.isdigit() or not 1 <= int(brut) <= TAILLE_MAX:
            raise ValidationError({"taille": f"Entier entre 1 et {TAILLE_MAX}."})
        date_publication = Subquery(
            Publication.objects.filter(document_id=OuterRef("pk"), etat=Publication.Etat.PUBLIE)
            .order_by("-date_publication")
            .values("date_publication")[:1]
        )
        base = services.rechercher(documents_publics(), {}, public=True)
        page = list(
            base.annotate(date_pub=date_publication).order_by("-date_pub", "-pk")[: int(brut)]
        )
        return Response(
            [{**_resultat(d, "", True), "date_publication": d.date_pub} for d in page]
        )
