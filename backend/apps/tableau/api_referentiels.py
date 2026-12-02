"""Listes de choix des formulaires internes : référentiels, services du périmètre, limites de dépôt."""

from django.conf import settings
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import roles
from apps.accounts.models import Service
from apps.accounts.policy import services_accessibles
from apps.ged import fichiers
from apps.referentiels.codes import abreviation_type_texte
from apps.referentiels.models import (
    Autorite,
    Categorie,
    Domaine,
    Langue,
    NiveauConfidentialite,
    StatutJuridique,
    TypeDocument,
    TypeTexte,
)

ROLES_DEPOT = {roles.AGENT_APMF, roles.AGENT_JURIDIQUE, roles.RESPONSABLE_JURIDIQUE}
ROLES_DEPOT_JURIDIQUE = {roles.AGENT_JURIDIQUE, roles.RESPONSABLE_JURIDIQUE}


def _options(modele):
    lignes = modele.objects.filter(actif=True).order_by("ordre", "libelle")
    return [{"code": o.code, "libelle": o.libelle} for o in lignes]


class ReferentielsView(APIView):
    """Lecture seule, réservée aux utilisateurs connectés. Les droits réels sont re-vérifiés au dépôt."""

    def get(self, request):
        roles_utilisateur = roles.roles_de(request.user)

        services = list(
            Service.objects.filter(pk__in=services_accessibles(request.user), actif=True).order_by(
                "libelle"
            )
        )
        codes_services = [s.code for s in services]
        defaut = request.user.service.code if request.user.service_id else None
        if defaut not in codes_services:
            defaut = codes_services[0] if codes_services else None

        autorisees = {e.lower() for e in getattr(settings, "DEPOT_EXTENSIONS", fichiers.MIME_PAR_EXTENSION)}
        extensions = sorted(e for e in autorisees if e in fichiers.MIME_PAR_EXTENSION)

        categories = Categorie.objects.filter(actif=True).order_by("ordre", "libelle")
        reponse = Response(
            {
                "types_document": _options(TypeDocument),
                "niveaux": [
                    {"code": n.code, "libelle": n.libelle, "rang": n.rang}
                    for n in NiveauConfidentialite.objects.filter(actif=True).order_by("rang")
                ],
                "categories": [
                    {
                        "code": c.code,
                        "libelle": c.libelle,
                        "parent": c.parent.code if c.parent_id else None,
                    }
                    for c in categories.select_related("parent")
                ],
                "langues": _options(Langue),
                "services": [{"code": s.code, "libelle": s.libelle} for s in services],
                "service_defaut": defaut,
                "peut_deposer": bool(roles_utilisateur & ROLES_DEPOT),
                "peut_deposer_juridique": bool(roles_utilisateur & ROLES_DEPOT_JURIDIQUE),
                "extensions": extensions,
                "taille_max_octets": getattr(
                    settings, "DEPOT_TAILLE_MAX_OCTETS", fichiers.TAILLE_MAX_DEFAUT
                ),
                "types_texte": [
                    {
                        "code": t.code,
                        "libelle": t.libelle,
                        "abreviation": abreviation_type_texte(t),
                    }
                    for t in TypeTexte.objects.filter(actif=True).order_by(
                        "ordre", "libelle"
                    )
                ],
                "autorites": _options(Autorite),
                "domaines": _options(Domaine),
                "statuts_juridiques": [
                    {
                        "code": s.code,
                        "libelle": s.libelle,
                        "autorise_publication": s.autorise_publication,
                    }
                    for s in StatutJuridique.objects.filter(actif=True).order_by("ordre", "libelle")
                ],
            }
        )
        reponse["Cache-Control"] = "private, no-store"
        return reponse
