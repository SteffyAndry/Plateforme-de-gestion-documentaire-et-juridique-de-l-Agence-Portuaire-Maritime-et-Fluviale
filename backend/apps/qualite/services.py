"""Contrôle qualité du corpus juridique (cahier des charges §37, §38).

Le périmètre est le corpus juridique (documents marqués « juridique », hors suppression logique).
Chaque anomalie est une requête sur la base : rien n'est stocké, les chiffres sont toujours à jour.
Les « relations manquantes » du §38 ne sont pas mesurables sans analyse juridique : on suit les
relations en attente de validation.
"""

from dataclasses import dataclass
from typing import Callable

from django.conf import settings
from django.db.models import Count, Q

from apps.ged.models import Document, Version
from apps.indexation.models import ContenuIndexe, TraitementFichier
from apps.juridique.models import RelationJuridique

BLANC = r"^\s*$"
OcrStatut = ContenuIndexe.OcrStatut


def seuil_ocr():
    return getattr(settings, "QUALITE_OCR_SEUIL", 60)


def base():
    return Document.objects.filter(est_juridique=True).exclude(
        etat_cycle=Document.EtatCycle.SUPPRIME_LOGIQUE
    )


# --------------------------------------------------------------------------- #
# Anomalies : chaque fonction renvoie les documents concernés
# --------------------------------------------------------------------------- #
def _sans_fiche():
    return base().filter(texte_juridique__isnull=True)


def _sans_source():
    return base().filter(texte_juridique__isnull=False, texte_juridique__source__regex=BLANC)


def _sans_date():
    return base().filter(texte_juridique__isnull=False, texte_juridique__date_texte__isnull=True)


def _sans_reference():
    return base().filter(
        texte_juridique__isnull=False, texte_juridique__reference_publication__regex=BLANC
    )


def _statut_inconnu():
    return base().filter(texte_juridique__isnull=False).filter(
        Q(texte_juridique__statut__isnull=True) | Q(texte_juridique__statut__code="non_verifie")
    )


def _a_verifier():
    return base().filter(texte_juridique__statut__code="a_verifier")


def _empreintes_partagees():
    return (
        Version.objects.filter(document__in=base())
        .order_by()
        .values("sha256")
        .annotate(n=Count("document", distinct=True))
        .filter(n__gt=1)
        .values("sha256")
    )


def _doublons():
    return base().filter(versions__sha256__in=_empreintes_partagees()).distinct()


def _illisibles():
    echecs = TraitementFichier.objects.filter(statut=TraitementFichier.Statut.ECHEC)
    return base().filter(pk__in=echecs.values("version__document_id"))


def _ocr_faible():
    faibles = ContenuIndexe.objects.filter(
        ocr_statut=OcrStatut.OK, ocr_qualite__lt=seuil_ocr()
    )
    return base().filter(pk__in=faibles.values("version__document_id"))


def _non_valides():
    return base().filter(Q(version_courante__isnull=True) | ~Q(version_courante__statut="VALIDEE"))


def _relations_en_attente():
    attente = RelationJuridique.objects.filter(valide_par__isnull=True)
    return base().filter(
        Q(texte_juridique__in=attente.values("texte_source_id"))
        | Q(texte_juridique__in=attente.values("texte_cible_id"))
    )


@dataclass(frozen=True)
class Anomalie:
    code: str
    libelle: str
    description: str
    ton: str  # alerte | attention | info
    requete: Callable


ANOMALIES = (
    Anomalie("sans_fiche", "Documents juridiques sans fiche",
             "Le document est marqué juridique mais sa fiche juridique n'a pas été créée.", "alerte", _sans_fiche),
    Anomalie("sans_source", "Textes sans source",
             "Aucune source officielle n'est renseignée : le texte ne pourra pas être publié.", "alerte", _sans_source),
    Anomalie("sans_date", "Textes sans date",
             "La date du texte est absente : elle est exigée pour la publication.", "attention", _sans_date),
    Anomalie("sans_reference", "Textes sans référence de publication",
             "La référence de publication (journal officiel, recueil…) est absente.", "attention", _sans_reference),
    Anomalie("statut_inconnu", "Textes au statut inconnu",
             "Le statut juridique est absent ou « non vérifié ».", "alerte", _statut_inconnu),
    Anomalie("a_verifier", "Textes à vérifier",
             "Le statut juridique est « à vérifier » : une vérification par le Service juridique est attendue.",
             "attention", _a_verifier),
    Anomalie("doublons", "Doublons",
             "Plusieurs documents contiennent exactement le même fichier (même empreinte SHA-256).",
             "attention", _doublons),
    Anomalie("illisibles", "Documents illisibles",
             "L'indexation ou la reconnaissance de caractères a échoué : le contenu n'est pas cherchable.",
             "alerte", _illisibles),
    Anomalie("ocr_faible", "OCR de mauvaise qualité",
             "La reconnaissance de caractères est inférieure au seuil de qualité : une nouvelle numérisation est conseillée.",
             "attention", _ocr_faible),
    Anomalie("relations_en_attente", "Relations en attente de validation",
             "Ces textes ont des relations juridiques que le responsable n'a pas encore validées.",
             "info", _relations_en_attente),
    Anomalie("non_valides", "Textes non validés",
             "La version courante n'a pas encore été validée par le Service juridique.", "info", _non_valides),
)
PAR_CODE = {a.code: a for a in ANOMALIES}


def anomalie(code):
    return PAR_CODE.get(code)


def synthese_anomalies():
    return [
        {
            "code": a.code,
            "libelle": a.libelle,
            "description": a.description,
            "ton": a.ton,
            "nombre": a.requete().count(),
        }
        for a in ANOMALIES
    ]


# --------------------------------------------------------------------------- #
# Indicateurs de qualité (§38)
# --------------------------------------------------------------------------- #
def _pourcentage(numerateur, denominateur):
    return None if denominateur == 0 else round(100 * numerateur / denominateur, 1)


def indicateurs():
    documents = base()
    total = documents.count()
    complets = (
        documents.filter(
            texte_juridique__isnull=False,
            texte_juridique__date_texte__isnull=False,
            texte_juridique__autorite__isnull=False,
        )
        .exclude(texte_juridique__numero__regex=BLANC)
        .exclude(texte_juridique__titre_officiel__regex=BLANC)
        .exclude(texte_juridique__source__regex=BLANC)
        .count()
    )
    contenus = ContenuIndexe.objects.filter(
        version_id__in=documents.values("version_courante_id"),
        ocr_statut__in=[OcrStatut.OK, OcrStatut.ECHEC, OcrStatut.EN_ATTENTE],
    )
    ocr_total = contenus.count()
    ocr_reussis = contenus.filter(ocr_statut=OcrStatut.OK).count()
    valides = documents.filter(version_courante__statut="VALIDEE").count()
    en_doublon = _doublons().count()

    def indicateur(code, libelle, description, numerateur, denominateur, sens):
        return {
            "code": code,
            "libelle": libelle,
            "description": description,
            "valeur": _pourcentage(numerateur, denominateur),
            "numerateur": numerateur,
            "denominateur": denominateur,
            "sens": sens,
        }

    return [
        indicateur("metadonnees", "Fiches juridiques complètes",
                   "Textes dont le numéro, le titre, la date, l'autorité et la source sont renseignés.",
                   complets, total, "haut"),
        indicateur("ocr", "Documents OCRisés avec succès",
                   "Parmi les documents numérisés, ceux dont la reconnaissance de caractères a réussi.",
                   ocr_reussis, ocr_total, "haut"),
        indicateur("valides", "Textes validés",
                   "Textes dont la version courante est validée par le Service juridique.",
                   valides, total, "haut"),
        indicateur("doublons", "Textes en doublon",
                   "Part des textes dont le fichier existe en plusieurs exemplaires.",
                   en_doublon, total, "bas"),
    ]


# --------------------------------------------------------------------------- #
# Lignes d'une liste d'anomalie (une page de documents)
# --------------------------------------------------------------------------- #
def _detail_doublons(documents):
    sortie = {}
    for document in documents:
        empreintes = list(Version.objects.filter(document=document).values_list("sha256", flat=True))
        autres = list(
            base()
            .filter(versions__sha256__in=empreintes)
            .exclude(pk=document.pk)
            .distinct()
            .order_by("titre")
            .values_list("titre", flat=True)[:3]
        )
        if autres:
            sortie[document.pk] = "Même fichier que : " + " ; ".join(autres)
    return sortie


def _detail_illisibles(documents):
    sortie = {}
    taches = (
        TraitementFichier.objects.filter(
            statut=TraitementFichier.Statut.ECHEC,
            version__document__in=[d.pk for d in documents],
        )
        .select_related("version")
        .order_by("id")
    )
    for tache in taches:
        cause = (tache.erreur or "cause non précisée")[:140]
        sortie[tache.version.document_id] = f"{tache.get_type_display()} en échec : {cause}"
    return sortie


def _detail_ocr(documents):
    sortie = {}
    contenus = ContenuIndexe.objects.filter(
        ocr_statut=OcrStatut.OK,
        ocr_qualite__lt=seuil_ocr(),
        version__document__in=[d.pk for d in documents],
    ).select_related("version")
    for contenu in contenus:
        qualite = f"{contenu.ocr_qualite:.1f}".replace(".", ",")
        sortie[contenu.version.document_id] = (
            f"Qualité de la reconnaissance : {qualite} sur 100 (seuil : {seuil_ocr()})"
        )
    return sortie


def _detail_relations(documents):
    attente = RelationJuridique.objects.filter(valide_par__isnull=True)
    sortie = {}
    for document in documents:
        nombre = attente.filter(
            Q(texte_source__document=document) | Q(texte_cible__document=document)
        ).count()
        sortie[document.pk] = f"{nombre} relation{'s' if nombre > 1 else ''} en attente de validation"
    return sortie


def _detail_non_valides(documents):
    sortie = {}
    for document in documents:
        version = document.version_courante
        if version is None:
            sortie[document.pk] = "Aucune version"
        else:
            libelle = getattr(version, "get_statut_display", lambda: version.statut)()
            sortie[document.pk] = f"Version courante : {str(libelle).lower()}"
    return sortie


DETAILS = {
    "doublons": _detail_doublons,
    "illisibles": _detail_illisibles,
    "ocr_faible": _detail_ocr,
    "relations_en_attente": _detail_relations,
    "non_valides": _detail_non_valides,
}


def lignes(code, documents):
    details = DETAILS.get(code, lambda docs: {})(documents)
    resultat = []
    for document in documents:
        texte = getattr(document, "texte_juridique", None)
        resultat.append(
            {
                "public_id": str(document.public_id),
                "titre": document.titre,
                "numero": texte.numero if texte else "",
                "statut": texte.statut.libelle if texte and texte.statut else None,
                "detail": details.get(document.pk, ""),
            }
        )
    return resultat
