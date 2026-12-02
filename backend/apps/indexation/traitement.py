"""Traitements asynchrones des versions déposées (cahier des charges §16, §34).

Le dépôt crée une tâche d'indexation en attente ; ce module la traite hors de la requête web.
L'indexation crée à son tour une tâche OCR pour les PDF numérisés et les images.
Lancement : python manage.py traiter_fichiers [--boucle]

Si Tesseract n'est pas disponible, les tâches OCR restent « en attente » : aucun texte n'est
jamais inventé.
"""

from datetime import timedelta
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from apps.ged import fichiers

from . import extraction, ocr
from .models import ContenuIndexe, TraitementFichier

TENTATIVES_MAX = 3
DELAI_BLOQUE = timedelta(minutes=30)

_Type = TraitementFichier.Type
_Statut = TraitementFichier.Statut
_Ocr = ContenuIndexe.OcrStatut


def planifier_indexation(version):
    """Met la version en file d'attente d'indexation (appelé dans la transaction du dépôt)."""
    return TraitementFichier.objects.create(version=version, type=_Type.INDEXATION)


def _indexer(version):
    chemin = fichiers.chemin_absolu(version.fichier_chemin)
    extension = Path(version.fichier_chemin).suffix.lower()
    texte = extraction.extraire_texte(chemin, extension)
    besoin_ocr = extraction.necessite_ocr(extension, texte)

    with transaction.atomic():
        contenu, _ = ContenuIndexe.objects.get_or_create(version=version)
        contenu.texte_natif = texte
        if contenu.ocr_statut != _Ocr.OK:
            contenu.ocr_statut = _Ocr.EN_ATTENTE if besoin_ocr else _Ocr.NON_APPLICABLE
        contenu.indexe_le = timezone.now()
        contenu.save(update_fields=["texte_natif", "ocr_statut", "indexe_le"])

        if besoin_ocr and contenu.ocr_statut == _Ocr.EN_ATTENTE:
            deja = TraitementFichier.objects.filter(
                version=version, type=_Type.OCR, statut__in=[_Statut.EN_ATTENTE, _Statut.EN_COURS]
            ).exists()
            if not deja:
                TraitementFichier.objects.create(version=version, type=_Type.OCR)


def _reconnaitre(version):
    chemin = fichiers.chemin_absolu(version.fichier_chemin)
    extension = Path(version.fichier_chemin).suffix.lower()
    resultat = ocr.reconnaitre_fichier(chemin, extension)

    with transaction.atomic():
        contenu, _ = ContenuIndexe.objects.get_or_create(version=version)
        contenu.texte_ocr = resultat.texte
        contenu.ocr_statut = _Ocr.OK
        contenu.ocr_qualite = resultat.qualite
        contenu.ocr_moteur = resultat.moteur
        contenu.indexe_le = timezone.now()
        contenu.save(
            update_fields=["texte_ocr", "ocr_statut", "ocr_qualite", "ocr_moteur", "indexe_le"]
        )


def _terminer(tache, statut, erreur=""):
    tache.statut = statut
    tache.erreur = erreur[:2000]
    tache.fin = timezone.now()
    tache.save(update_fields=["statut", "erreur", "fin"])


def _echouer(tache, message):
    """Échec définitif ; pour l'OCR, le statut du contenu l'indique aussi."""
    _terminer(tache, _Statut.ECHEC, message)
    if tache.type == _Type.OCR:
        ContenuIndexe.objects.filter(version=tache.version).update(ocr_statut=_Ocr.ECHEC)


_ERREURS_DEFINITIVES = (
    extraction.ExtractionImpossible,
    fichiers.FichierRefuse,
    FileNotFoundError,
    ocr.OcrEchec,
)


def _executer(tache):
    action = _indexer if tache.type == _Type.INDEXATION else _reconnaitre
    try:
        action(tache.version)
    except _ERREURS_DEFINITIVES as erreur:
        # Erreur définitive : relancer ne changerait rien.
        _echouer(tache, str(erreur) or type(erreur).__name__)
    except Exception as erreur:
        message = f"{type(erreur).__name__}: {erreur}"
        if tache.tentatives >= TENTATIVES_MAX:
            _echouer(tache, message)
        else:
            tache.statut = _Statut.EN_ATTENTE
            tache.erreur = message[:2000]
            tache.save(update_fields=["statut", "erreur"])
    else:
        _terminer(tache, _Statut.OK)


def _types_actifs():
    """Le worker d'indexation traite uniquement les tâches d'indexation."""
    return [_Type.INDEXATION]


def _reserver(types, exclus):
    """Prend la plus ancienne tâche en attente (verrou : plusieurs workers sans conflit)."""
    with transaction.atomic():
        tache = (
            TraitementFichier.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related("version")
            .filter(type__in=types, statut=_Statut.EN_ATTENTE)
            .exclude(pk__in=exclus)
            .order_by("created_at", "id")
            .first()
        )
        if tache is None:
            return None
        tache.statut = _Statut.EN_COURS
        tache.debut = timezone.now()
        tache.fin = None
        tache.tentatives += 1
        tache.save(update_fields=["statut", "debut", "fin", "tentatives"])
        return tache


def reprendre_bloques(types=None):
    """Remet en file les tâches abandonnées, limitées aux types demandés."""
    if types is None:
        types = [_Type.INDEXATION, _Type.OCR]

    seuil = timezone.now() - DELAI_BLOQUE
    for tache in TraitementFichier.objects.filter(
        type__in=types, statut=_Statut.EN_COURS, debut__lt=seuil
    ).select_related("version"):
        if tache.tentatives >= TENTATIVES_MAX:
            _echouer(tache, "Traitement interrompu.")
        else:
            tache.statut = _Statut.EN_ATTENTE
            tache.save(update_fields=["statut"])

def traiter_en_attente(limite=20):
    """Traite jusqu'à `limite` tâches. Une tâche en nouvel essai attend le passage suivant."""
    types = _types_actifs()
    reprendre_bloques(types)
    traitees = 0
    vues = []
    while traitees < limite:
        tache = _reserver(types, vues)
        if tache is None:
            break
        vues.append(tache.pk)
        _executer(tache)
        traitees += 1
    return traitees


def traiter_ocr_en_attente(limite=20):
    """Traite uniquement les tâches OCR (worker dédié, distinct du worker d'indexation).

    Renvoie 0 sans rien faire si Tesseract est indisponible : les tâches restent en attente.
    """
    if not ocr.disponible():
        return 0
    types = [_Type.OCR]
    reprendre_bloques(types)
    traitees = 0
    vues = []
    while traitees < limite:
        tache = _reserver(types, vues)
        if tache is None:
            break
        vues.append(tache.pk)
        _executer(tache)
        traitees += 1
    return traitees
