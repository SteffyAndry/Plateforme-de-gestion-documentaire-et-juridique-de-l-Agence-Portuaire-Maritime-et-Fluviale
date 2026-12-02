"""Relations juridiques entre textes (cahier des charges §10, §39).

Les relations sont enregistrées dans leur sens principal. Une relation demandée dans le sens
inverse (« est modifié par ») est retournée automatiquement. Aucune relation ne modifie le
statut d'un texte : le statut reste validé par le Service juridique (CDC §7).
"""

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts import policy, roles
from apps.accounts.policy import Action
from apps.audit.models import AuditLog
from apps.audit.services import journaliser
from apps.referentiels.models import TypeRelation

from .models import RelationJuridique, TexteJuridique

JURIDIQUES = frozenset({roles.AGENT_JURIDIQUE, roles.RESPONSABLE_JURIDIQUE})
LIMITE_RELATIONS = 200
LIMITE_CHOIX = 10


class ErreurRelation(Exception):
    """Opération impossible (message destiné à l'utilisateur)."""


def _refuser(utilisateur, document, code, request):
    journaliser(
        AuditLog.Action.REFUS_ACCES,
        utilisateur=utilisateur,
        objet=document,
        request=request,
        resultat=AuditLog.Resultat.REFUS,
        nouvelle_valeur={"action_demandee": f"RELATION_{code.upper()}"},
    )
    raise PermissionDenied("Accès refusé.")


def _exiger_juridique(utilisateur, document, code, request):
    if not (roles.roles_de(utilisateur) & JURIDIQUES):
        _refuser(utilisateur, document, code, request)


def _texte(document):
    texte = TexteJuridique.objects.filter(document=document).select_related("type_texte").first()
    if texte is None:
        raise ErreurRelation("Ce document n'a pas de fiche juridique : créez-la d'abord.")
    return texte


def _message_base(erreur):
    lignes = str(erreur).strip().splitlines()
    return lignes[0] if lignes else "Opération refusée par les règles de la base de données."


def types_relation():
    lignes = TypeRelation.objects.filter(actif=True).order_by("ordre", "libelle")
    return [{"code": t.code, "libelle": t.libelle} for t in lignes]


def creer_relation(*, document, utilisateur, type_relation, cible_document, date_effet=None,
                   precision="", request=None):
    _exiger_juridique(utilisateur, document, "creer", request)
    if document.pk == cible_document.pk:
        raise ErreurRelation("Un texte ne peut pas être relié à lui-même.")

    source, cible = _texte(document), _texte(cible_document)
    if not policy.peut(utilisateur, Action.CONSULTER, cible_document):
        raise ErreurRelation("Texte cible introuvable.")

    if not type_relation.est_principal:
        if type_relation.inverse is None:
            raise ErreurRelation("Ce type de relation n'a pas de sens inverse défini.")
        type_relation = type_relation.inverse
        source, cible = cible, source

    if RelationJuridique.objects.filter(
        texte_source=source, texte_cible=cible, type_relation=type_relation
    ).exists():
        raise ErreurRelation("Cette relation existe déjà.")

    validation = {}
    if roles.RESPONSABLE_JURIDIQUE in roles.roles_de(utilisateur):
        validation = {"valide_par": utilisateur, "date_validation": timezone.now()}
    try:
        with transaction.atomic():
            relation = RelationJuridique.objects.create(
                texte_source=source,
                texte_cible=cible,
                type_relation=type_relation,
                date_effet=date_effet,
                precision=(precision or "").strip(),
                cree_par=utilisateur,
                **validation,
            )
            journaliser(
                AuditLog.Action.CREATION,
                utilisateur=utilisateur,
                objet=document,
                request=request,
                nouvelle_valeur={
                    "relation": f"{source.numero} {type_relation.code} {cible.numero}",
                    "validee": bool(validation),
                },
            )
    except IntegrityError as erreur:
        raise ErreurRelation(_message_base(erreur)) from erreur
    return relation


def valider_relation(relation, document, utilisateur, request=None):
    if roles.RESPONSABLE_JURIDIQUE not in roles.roles_de(utilisateur):
        _refuser(utilisateur, document, "valider", request)
    if relation.valide_par_id is not None:
        raise ErreurRelation("Cette relation est déjà validée.")
    with transaction.atomic():
        RelationJuridique.objects.filter(pk=relation.pk).update(
            valide_par=utilisateur, date_validation=timezone.now()
        )
        journaliser(
            AuditLog.Action.VALIDATION,
            utilisateur=utilisateur,
            objet=document,
            request=request,
            nouvelle_valeur={"relation_id": relation.pk},
        )


def supprimer_relation(relation, document, utilisateur, request=None):
    _exiger_juridique(utilisateur, document, "supprimer", request)
    if relation.valide_par_id is not None:
        raise ErreurRelation(
            "Une relation validée est conservée pour la traçabilité : elle ne peut pas être supprimée."
        )
    with transaction.atomic():
        identifiant = relation.pk
        relation.delete()
        journaliser(
            AuditLog.Action.MODIFICATION,
            utilisateur=utilisateur,
            objet=document,
            request=request,
            nouvelle_valeur={"relation_supprimee": identifiant},
        )


def lister(document, utilisateur):
    mes_roles = roles.roles_de(utilisateur)
    juridique = bool(mes_roles & JURIDIQUES)
    responsable = roles.RESPONSABLE_JURIDIQUE in mes_roles
    texte = TexteJuridique.objects.filter(document=document).first()
    if texte is None:
        return {"existe": False, "peut_ajouter": False, "types": [], "relations": []}

    lignes = (
        RelationJuridique.objects.filter(Q(texte_source=texte) | Q(texte_cible=texte))
        .select_related(
            "type_relation",
            "type_relation__inverse",
            "texte_source__document",
            "texte_source__type_texte",
            "texte_cible__document",
            "texte_cible__type_texte",
            "cree_par",
            "valide_par",
        )
        .order_by("id")[:LIMITE_RELATIONS]
    )
    elements = []
    for relation in lignes:
        entrante = relation.texte_cible_id == texte.pk
        autre = relation.texte_source if entrante else relation.texte_cible
        validee = relation.valide_par_id is not None
        if not juridique and not (validee and policy.peut(utilisateur, Action.CONSULTER, autre.document)):
            continue
        type_ = relation.type_relation
        libelle = type_.inverse.libelle if entrante and type_.inverse_id else type_.libelle
        elements.append(
            {
                "id": relation.pk,
                "sens": "entrante" if entrante else "sortante",
                "relation": libelle,
                "autre": {
                    "public_id": str(autre.document.public_id),
                    "titre": autre.titre_officiel,
                    "numero": autre.numero,
                    "annee": autre.annee,
                    "type": autre.type_texte.libelle,
                },
                "date_effet": relation.date_effet,
                "precision": relation.precision,
                "validee": validee,
                "valide_par": relation.valide_par.get_username() if validee and juridique else None,
                "date_validation": relation.date_validation,
                "cree_par": relation.cree_par.get_username() if juridique else None,
                "effet_sur_statut": type_.effet_sur_statut,
                "peut_valider": responsable and not validee,
                "peut_supprimer": juridique and not validee,
            }
        )
    return {
        "existe": True,
        "peut_ajouter": juridique,
        "types": types_relation() if juridique else [],
        "relations": elements,
    }


def chercher_textes(utilisateur, recherche, exclure=None):
    """Aide au choix du texte à relier : numéro ou titre, dans le périmètre de l'utilisateur."""
    if not (roles.roles_de(utilisateur) & JURIDIQUES):
        raise PermissionDenied("Accès refusé.")
    recherche = (recherche or "").strip()
    if len(recherche) < 2:
        return []
    textes = (
        TexteJuridique.objects.filter(document__in=policy.queryset_visible(utilisateur).values("pk"))
        .filter(
            Q(numero__icontains=recherche)
            | Q(titre_officiel__icontains=recherche)
            | Q(document__titre__icontains=recherche)
        )
        .select_related("document", "type_texte")
    )
    if exclure is not None:
        textes = textes.exclude(document=exclure)
    return [
        {
            "public_id": str(t.document.public_id),
            "titre": t.titre_officiel,
            "numero": t.numero,
            "annee": t.annee,
            "type": t.type_texte.libelle,
        }
        for t in textes.order_by("-date_texte", "numero")[:LIMITE_CHOIX]
    ]
