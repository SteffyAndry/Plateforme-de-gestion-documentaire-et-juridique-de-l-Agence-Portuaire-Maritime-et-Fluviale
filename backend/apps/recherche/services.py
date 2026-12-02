"""Moteur de recherche JDoc APMF (cahier des charges §17, §19, §40).

Sécurité : le moteur ne décide jamais de la visibilité. Il reçoit un queryset de départ déjà
filtré (queryset_visible pour les agents, documents_publics pour le portail) et ne fait
qu'ajouter des filtres : un document hors périmètre ne peut donc jamais sortir.
"""

import re
import unicodedata

from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db import connection
from django.db.models import (
    ExpressionWrapper,
    Exists,
    F,
    FloatField,
    OuterRef,
    Q,
    Subquery,
    Value,
)
from django.db.models.expressions import RawSQL
from django.db.models.functions import Coalesce

from apps.ged.models import Document
from apps.indexation.models import ContenuIndexe
from apps.juridique.models import TexteJuridique
from apps.publication.models import Publication

CONFIG = "public.fr_unaccent"
TRIS = ("pertinence", "date", "titre")
LIMITE_ANALYSE_EXTRAIT = 2_000_000

RELATIONS_PUBLIQUES = ("type_document", "texte_juridique__statut", "texte_juridique__type_texte")
RELATIONS_INTERNES = RELATIONS_PUBLIQUES + ("service", "niveau_confidentialite")

_ACCENTS = {
    "a": "aàâäáãå",
    "c": "cç",
    "e": "eéèêë",
    "i": "iîïíì",
    "o": "oôöóòõ",
    "u": "uùûüú",
    "y": "yÿý",
    "n": "nñ",
}


def champ_version(public):
    """Nom de l'attribut qui porte la version dont on lit le contenu."""
    return "version_publiee_pk" if public else "version_courante_id"


def _requete(texte):
    return SearchQuery(texte, config=CONFIG, search_type="plain")


def _version_publiee():
    """Le portail lit la version PUBLIÉE, pas forcément la version courante."""
    return Subquery(
        Publication.objects.filter(document_id=OuterRef("pk"), etat=Publication.Etat.PUBLIE)
        .order_by("-date_publication")
        .values("version_id")[:1]
    )


def _rang_document(texte):
    table = connection.ops.quote_name(Document._meta.db_table)
    return RawSQL(
        f"ts_rank({table}.search_vector, plainto_tsquery('{CONFIG}', %s))",
        [texte],
        output_field=FloatField(),
    )


def _ids_documents(texte):
    """Documents dont le vecteur (titre, référence, mots-clés, description, source) correspond."""
    return Document.objects.extra(
        where=[f"search_vector @@ plainto_tsquery('{CONFIG}', %s)"], params=[texte]
    ).values("pk")


def _ids_textes_juridiques(texte):
    """Documents dont la fiche juridique (titre officiel, numéro, objet...) correspond."""
    return TexteJuridique.objects.extra(
        where=[f"search_vector @@ plainto_tsquery('{CONFIG}', %s)"], params=[texte]
    ).values("document_id")


def _filtrer_par_texte(qs, texte, champ):
    """Filtre les documents qui correspondent au texte et les classe par pertinence.

    Le classement sur le contenu indexé (ts_rank) est la partie coûteuse : il lit le texte indexé
    de chaque document. Il n'est donc calculé que pour les `plafond` correspondances les plus
    récentes (réglage JDOC_RECHERCHE_PLAFOND_PERTINENCE, 300 par défaut). Le classement sur le
    titre, la référence et les mots-clés reste calculé pour tous les documents. Le nombre total
    de résultats et la pagination ne sont pas affectés.
    """
    from django.conf import settings as reglages
    from django.db.models import Case, When

    plafond = int(getattr(reglages, "JDOC_RECHERCHE_PLAFOND_PERTINENCE", 300))
    requete = _requete(texte)
    contenu = ContenuIndexe.objects.filter(version_id=OuterRef(champ), search_vector=requete)
    qs = qs.annotate(a_contenu=Exists(contenu)).filter(
        Q(pk__in=_ids_documents(texte))
        | Q(pk__in=_ids_textes_juridiques(texte))
        | Q(a_contenu=True)
        | Q(reference__icontains=texte)
        | Q(metadonnees_ext__informations_complementaires__code__icontains=texte)
        | Q(texte_juridique__numero__icontains=texte)
        | Q(texte_juridique__reference_publication__icontains=texte)
    )
    candidats = qs.order_by(F("date_ref").desc(nulls_last=True), "-pk").values("pk")[:plafond]
    rang_contenu = Subquery(
        contenu.annotate(r=SearchRank("search_vector", requete)).values("r")[:1],
        output_field=FloatField(),
    )
    return qs.annotate(
        rang_contenu=Case(
            When(
                pk__in=candidats,
                then=Coalesce(rang_contenu, Value(0.0), output_field=FloatField()),
            ),
            default=Value(0.0),
            output_field=FloatField(),
        ),
        rang_document=Coalesce(_rang_document(texte), Value(0.0), output_field=FloatField()),
    ).annotate(
        rang=ExpressionWrapper(
            F("rang_document") * 2 + F("rang_contenu"), output_field=FloatField()
        )
    )


def _filtrer(qs, c, public):
    if c.get("type_document"):
        qs = qs.filter(type_document__code=c["type_document"])
    if c.get("type_texte"):
        qs = qs.filter(texte_juridique__type_texte__code=c["type_texte"])
    if c.get("numero"):
        qs = qs.filter(texte_juridique__numero__icontains=c["numero"])
    if c.get("annee"):
        qs = qs.filter(
            Q(texte_juridique__annee=c["annee"])
            | Q(texte_juridique__annee__isnull=True, date_ref__year=c["annee"])
        )
    if c.get("date"):
        qs = qs.filter(date_ref=c["date"])
    if c.get("date_debut"):
        qs = qs.filter(date_ref__gte=c["date_debut"])
    if c.get("date_fin"):
        qs = qs.filter(date_ref__lte=c["date_fin"])
    if c.get("autorite"):
        qs = qs.filter(texte_juridique__autorite__code=c["autorite"])
    if c.get("domaine"):
        qs = qs.filter(texte_juridique__domaine__code=c["domaine"])
    if c.get("statut"):
        qs = qs.filter(texte_juridique__statut__code=c["statut"])
    if c.get("categorie"):
        qs = qs.filter(categorie__code=c["categorie"])
    if c.get("juridique"):
        qs = qs.filter(est_juridique=(c["juridique"] == "true"))
    if not public:
        if c.get("service"):
            qs = qs.filter(service__code=c["service"])
        if c.get("niveau"):
            qs = qs.filter(niveau_confidentialite__code=c["niveau"])
        if c.get("auteur"):
            qs = qs.filter(auteur__icontains=c["auteur"])
    return qs


def _ordre(tri, avec_texte):
    if tri == "titre":
        return ["titre", "pk"]
    if tri == "date":
        return [F("date_ref").desc(nulls_last=True), "-pk"]
    if avec_texte:
        return [F("rang").desc(), F("date_ref").desc(nulls_last=True), "-pk"]
    return [F("date_ref").desc(nulls_last=True), "-date_integration", "-pk"]


def rechercher(base, criteres, public=False):
    """Recherche dans `base` (queryset de Document déjà restreint aux documents visibles)."""
    texte = (criteres.get("q") or "").strip()
    relations = RELATIONS_PUBLIQUES if public else RELATIONS_INTERNES
    qs = base.select_related(*relations)
    qs = qs.annotate(date_ref=Coalesce("texte_juridique__date_texte", "date_document"))
    if public:
        qs = qs.annotate(version_publiee_pk=_version_publiee())
    qs = _filtrer(qs, criteres, public)
    if texte:
        qs = _filtrer_par_texte(qs, texte, champ_version(public))
    return qs.order_by(*_ordre(criteres.get("tri"), bool(texte)))


# --------------------------------------------------------------------------- #
# Extrait pertinent (texte brut, jamais de HTML : pas de risque XSS)
# --------------------------------------------------------------------------- #
def _sans_accent(texte):
    decompose = unicodedata.normalize("NFKD", texte)
    return "".join(c for c in decompose if not unicodedata.combining(c)).lower()


def _termes(texte):
    return [t for t in re.findall(r"\w+", _sans_accent(texte)) if len(t) >= 3][:8]


def _motif_terme(terme):
    morceaux = []
    for caractere in terme:
        classe = _ACCENTS.get(caractere)
        morceaux.append(f"[{classe}]" if classe else re.escape(caractere))
    return "".join(morceaux)


def _extrait_de(texte, motif):
    texte = (texte or "")[:LIMITE_ANALYSE_EXTRAIT]
    trouve = motif.search(texte)
    if not trouve:
        return ""
    debut = max(0, trouve.start() - 100)
    fin = min(len(texte), trouve.end() + 200)
    morceau = " ".join(texte[debut:fin].split())
    return ("\u2026 " if debut > 0 else "") + morceau + (" \u2026" if fin < len(texte) else "")


def extraits(documents, texte, public=False):
    """{pk du document: extrait} pour la page de résultats uniquement (liste de Document)."""
    termes = _termes(texte or "")
    if not termes or not documents:
        return {}
    champ = champ_version(public)
    par_version = {}
    for document in documents:
        version_id = getattr(document, champ)
        if version_id:
            par_version[version_id] = document.pk
    if not par_version:
        return {}
    motif = re.compile("|".join(_motif_terme(t) for t in termes), re.IGNORECASE)
    resultat = {}
    lignes = ContenuIndexe.objects.filter(version_id__in=list(par_version)).values_list(
        "version_id", "texte_natif", "texte_ocr"
    )
    for version_id, natif, texte_ocr in lignes:
        extrait = _extrait_de(natif, motif) or _extrait_de(texte_ocr, motif)
        if extrait:
            resultat[par_version[version_id]] = extrait
    return resultat
