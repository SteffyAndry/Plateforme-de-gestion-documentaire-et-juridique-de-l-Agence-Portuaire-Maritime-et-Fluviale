"""Listes de choix des formulaires internes : référentiels, services du périmètre, limites de dépôt.

Ces informations aident l'interface à contrôler la saisie ; le serveur re-vérifie tout au dépôt.
"""

from django.conf import settings

from apps.accounts import roles
from apps.accounts.models import Service
from apps.accounts.policy import services_accessibles
from apps.ged import fichiers
from apps.referentiels.models import Categorie, Langue, NiveauConfidentialite, TypeDocument

from .services import ROLES_GED

ROLES_DEPOT = ROLES_GED
ROLES_DEPOT_JURIDIQUE = {roles.AGENT_JURIDIQUE, roles.RESPONSABLE_JURIDIQUE}


def _simples(queryset):
    return [{"code": o.code, "libelle": o.libelle} for o in queryset]


def options_depot(utilisateur):
    roles_utilisateur = roles.roles_de(utilisateur)
    autorisees = {
        e.lower() for e in getattr(settings, "DEPOT_EXTENSIONS", fichiers.MIME_PAR_EXTENSION)
    }
    extensions = sorted(autorisees & set(fichiers.MIME_PAR_EXTENSION))
    taille_max = getattr(settings, "DEPOT_TAILLE_MAX_OCTETS", fichiers.TAILLE_MAX_DEFAUT)

    services = Service.objects.filter(
        pk__in=services_accessibles(utilisateur), actif=True
    ).order_by("libelle")
    categories = Categorie.objects.filter(actif=True).select_related("parent").order_by(
        "ordre", "libelle"
    )
    niveaux = NiveauConfidentialite.objects.filter(actif=True).order_by("rang")

    return {
        "peut_deposer": bool(roles_utilisateur & ROLES_DEPOT),
        "peut_deposer_juridique": bool(roles_utilisateur & ROLES_DEPOT_JURIDIQUE),
        "service_defaut": utilisateur.service.code if utilisateur.service_id else None,
        "extensions": extensions,
        "taille_max_octets": taille_max,
        "types_document": _simples(TypeDocument.objects.filter(actif=True).order_by("ordre", "libelle")),
        "niveaux": [{"code": n.code, "libelle": n.libelle, "rang": n.rang} for n in niveaux],
        "categories": [
            {
                "code": c.code,
                "libelle": c.libelle,
                "parent": c.parent.code if c.parent_id else None,
            }
            for c in categories
        ],
        "langues": _simples(Langue.objects.filter(actif=True).order_by("ordre", "libelle")),
        "services": _simples(services),
    }
