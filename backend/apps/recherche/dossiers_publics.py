"""Index des dossiers accessibles depuis le portail public.

Un dossier n'est exposé que s'il est actif, public, et s'il contient
au moins un document réellement publié, directement ou en descendant.
Tous ses ancêtres doivent également être actifs et publics.
"""

from collections import defaultdict

from apps.accounts.policy import RANG_PUBLIC, documents_publics
from apps.ged.models import Dossier


def construire_index_dossiers_publics():
    dossiers = list(
        Dossier.objects.filter(
            etat=Dossier.Etat.ACTIF,
            niveau_confidentialite__rang=RANG_PUBLIC,
        )
        .order_by("chemin", "nom")
        .values("pk", "public_id", "nom", "parent_id")
    )

    par_pk = {d["pk"]: d for d in dossiers}
    chaines = {}

    # Chaque dossier doit avoir une chaîne complète d'ancêtres publics.
    for pk in par_pk:
        chaine = []
        courant = pk
        visites = set()
        valide = True

        while courant is not None:
            if courant in visites or courant not in par_pk:
                valide = False
                break
            visites.add(courant)
            chaine.append(courant)
            courant = par_pk[courant]["parent_id"]

        if valide:
            chaines[pk] = tuple(chaine)

    comptes = defaultdict(int)

    # La source de vérité reste documents_publics().
    dossiers_documents = (
        documents_publics()
        .filter(dossier__isnull=False)
        .values_list("dossier_id", flat=True)
    )

    for dossier_id in dossiers_documents:
        chaine = chaines.get(dossier_id)
        if not chaine:
            continue
        for parent_id in chaine:
            comptes[parent_id] += 1

    visibles = {pk for pk, nombre in comptes.items() if nombre > 0}

    par_public_id = {
        str(par_pk[pk]["public_id"]): par_pk[pk]
        for pk in visibles
    }

    return {
        "par_pk": par_pk,
        "chaines": chaines,
        "comptes": comptes,
        "visibles": visibles,
        "par_public_id": par_public_id,
    }


def ids_dossiers_sous(index, dossier_pk):
    """Dossier choisi et descendants publics contenant des documents."""
    return {
        pk
        for pk in index["visibles"]
        if dossier_pk in index["chaines"].get(pk, ())
    }
