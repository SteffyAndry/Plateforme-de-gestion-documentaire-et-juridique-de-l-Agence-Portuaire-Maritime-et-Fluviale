from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db.models import F

from apps.ged.models import Document
from apps.juridique.models import TexteJuridique

from .models import ContenuIndexe

CONFIG = "public.fr_unaccent"


def _plein_texte(modele, query_string, limit):
    """Recherche plein texte sur la colonne search_vector (tenue à jour par un trigger PostgreSQL)."""
    if not query_string or not query_string.strip():
        return modele.objects.none()

    return modele.objects.extra(
        select={"rank": f"ts_rank(search_vector, plainto_tsquery('{CONFIG}', %s))"},
        select_params=[query_string],
        where=[f"search_vector @@ plainto_tsquery('{CONFIG}', %s)"],
        params=[query_string],
        order_by=["-rank"],
    )[:limit]


def rechercher_documents(query_string, limit=50):
    """Recherche plein texte dans les documents GED (titre, référence, mots-clés, description, source)."""
    return _plein_texte(Document, query_string, limit)


def rechercher_textes_juridiques(query_string, limit=50):
    """Recherche plein texte dans les textes juridiques (titre officiel, numéro, référence, objet, source)."""
    return _plein_texte(TexteJuridique, query_string, limit)


def rechercher_contenus(query_string, limit=50):
    """Recherche plein texte dans le contenu (texte natif et OCR) des versions."""
    if not query_string or not query_string.strip():
        return ContenuIndexe.objects.none()

    requete = SearchQuery(query_string, config=CONFIG, search_type="plain")
    return (
        ContenuIndexe.objects.filter(search_vector=requete)
        .annotate(rank=SearchRank(F("search_vector"), requete))
        .order_by("-rank")[:limit]
    )


def recherche_approximative_titre(query_string, limit=20):
    """Recherche par trigrammes (tolérance aux fautes de frappe) sur le titre des documents."""
    if not query_string or len(query_string.strip()) < 3:
        return Document.objects.none()

    return Document.objects.extra(
        select={"similarity": "similarity(titre, %s)"},
        select_params=[query_string],
        where=["similarity(titre, %s) > 0.2"],
        params=[query_string],
        order_by=["-similarity"],
    )[:limit]


def rechercher_par_numero_ou_reference(fragment, limit=50):
    """Retrouve un texte par fragment de numéro ou de référence de publication (insensible à la casse)."""
    if not fragment or len(fragment.strip()) < 2:
        return TexteJuridique.objects.none()

    motif = f"%{fragment.strip()}%"
    return TexteJuridique.objects.extra(
        where=["(numero ILIKE %s OR reference_publication ILIKE %s)"],
        params=[motif, motif],
        order_by=["numero"],
    )[:limit]
