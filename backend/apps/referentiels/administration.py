"""Administration des référentiels (cahier des charges §31).

Règles appliquées :
- lecture : administrateur applicatif, agents juridiques, responsable du Service juridique ;
- écriture : selon le référentiel (voir RUBRIQUES). Les référentiels qui portent une décision
  juridique (statuts, types de texte, domaines, autorités, types de relation, règles de
  conservation, libellés des niveaux de confidentialité) sont réservés au responsable du
  Service juridique (§7, §49) ; les autres à l'administrateur applicatif (§6.2) ;
- aucun élément n'est supprimé : on le désactive ;
- le code d'un élément ne change jamais (il est utilisé par le programme et les statistiques) ;
- chaque création, modification ou changement d'activation est journalisé (ancienne et nouvelle valeur).
"""

from collections.abc import Mapping
from dataclasses import dataclass
import re

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Count
from rest_framework import serializers

from apps.accounts import roles
from apps.accounts.models import Service
from apps.accounts.policy import RANG_PUBLIC
from apps.audit.models import AuditLog
from apps.audit.services import journaliser
from apps.ged.models import Document
from apps.publication.models import Publication

from . import models as ref


class ErreurAdministration(Exception):
    """Règle métier non respectée (renvoyée en HTTP 400)."""


ADMIN = frozenset({roles.ADMIN_APPLICATIF})
JURIDIQUE = frozenset({roles.RESPONSABLE_JURIDIQUE})
LECTURE = frozenset(
    {roles.ADMIN_APPLICATIF, roles.AGENT_JURIDIQUE, roles.RESPONSABLE_JURIDIQUE}
)

CODE_VALIDE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


@dataclass(frozen=True)
class Champ:
    nom: str
    libelle: str
    type: str  # texte | long | entier | booleen | choix | reference
    obligatoire: bool = False
    creation_seule: bool = False  # jamais modifiable après la création
    une_fois: bool = False  # modifiable seulement tant qu'il est vide
    choix: tuple = ()  # ((valeur, libellé), ...)
    longueur: int = 255
    minimum: int = 0
    maximum: int = 32767
    aide: str = ""
    sensible: bool = False  # effet immédiat sur le portail public ou la logique juridique


@dataclass(frozen=True)
class Rubrique:
    slug: str
    libelle: str
    description: str
    modele: type
    ecriture: frozenset
    champs: tuple
    creation: bool = True
    desactivable: bool = True
    codes_proteges: frozenset = frozenset()
    lecture_seule: tuple = ()
    tri: tuple = ("ordre", "libelle")


LIBELLE = Champ("libelle", "Libellé", "texte", obligatoire=True)
DESCRIPTION = Champ("description", "Description", "long", longueur=2000)
ORDRE = Champ(
    "ordre",
    "Ordre d'affichage",
    "entier",
    aide="Plus le nombre est petit, plus l'élément apparaît tôt dans les listes.",
)
BASE = (LIBELLE, DESCRIPTION, ORDRE)
PARENT = Champ("parent", "Élément parent", "reference")

RUBRIQUES = (
    Rubrique(
        "types-document",
        "Types de document",
        "Nature des documents de la GED (note, contrat, rapport…).",
        ref.TypeDocument,
        ADMIN,
        BASE,
    ),
    Rubrique(
        "categories",
        "Catégories",
        "Classification des documents, organisée en arbre.",
        ref.Categorie,
        ADMIN,
        BASE + (PARENT,),
    ),
    Rubrique(
        "langues",
        "Langues",
        "Langues des documents.",
        ref.Langue,
        ADMIN,
        BASE,
    ),
    Rubrique(
        "services",
        "Directions et services",
        "Organisation de l'APMF : elle détermine le périmètre de consultation des documents.",
        Service,
        ADMIN,
        (
            LIBELLE,
            Champ(
                "niveau",
                "Niveau",
                "choix",
                obligatoire=True,
                choix=tuple(Service.Niveau.choices),
            ),
            PARENT,
        ),
        tri=("code",),
    ),
    Rubrique(
        "statuts",
        "Statuts juridiques",
        "Décider qu'un statut autorise la publication est une décision juridique : "
        "ce réglage agit immédiatement sur le portail public.",
        ref.StatutJuridique,
        JURIDIQUE,
        BASE
        + (
            Champ(
                "autorise_publication",
                "Autorise la publication",
                "booleen",
                sensible=True,
                aide="Un texte validé et publié avec ce statut apparaît sur le portail public.",
            ),
            Champ(
                "est_applicable",
                "Texte applicable",
                "booleen",
                sensible=True,
                aide="Un texte à ce statut est considéré comme applicable.",
            ),
        ),
        codes_proteges=frozenset({"non_verifie", "a_verifier", "en_vigueur", "abroge"}),
    ),
    Rubrique(
        "types-texte",
        "Types de texte juridique",
        "Loi, décret, arrêté, circulaire…",
        ref.TypeTexte,
        JURIDIQUE,
        BASE,
    ),
    Rubrique(
        "domaines",
        "Domaines juridiques",
        "Domaines auxquels se rattachent les textes.",
        ref.Domaine,
        JURIDIQUE,
        BASE,
    ),
    Rubrique(
        "autorites",
        "Autorités émettrices",
        "Autorités qui émettent les textes.",
        ref.Autorite,
        JURIDIQUE,
        BASE,
    ),
    Rubrique(
        "types-relation",
        "Types de relation entre textes",
        "Modifie, abroge, remplace, complète… Le sens inverse se renseigne une seule fois.",
        ref.TypeRelation,
        JURIDIQUE,
        BASE
        + (
            Champ(
                "effet_sur_statut",
                "Propose un changement de statut",
                "booleen",
                sensible=True,
                aide="Une relation validée de ce type génère une proposition de statut sur le texte cible.",
            ),
            Champ(
                "est_principal",
                "Sens enregistré en base",
                "booleen",
                creation_seule=True,
                aide="Le sens inverse est déduit à l'affichage.",
            ),
            Champ(
                "inverse",
                "Type inverse",
                "reference",
                une_fois=True,
                aide="Ex. « modifie » a pour inverse « est modifié par ».",
            ),
        ),
    ),
    Rubrique(
        "regles-conservation",
        "Règles de conservation",
        "Durées et sort final des documents.",
        ref.RegleConservation,
        JURIDIQUE,
        BASE
        + (
            Champ(
                "duree_mois",
                "Durée de conservation (mois)",
                "entier",
                minimum=1,
                maximum=1200,
                aide="Vide = durée illimitée.",
            ),
            Champ(
                "sort_final",
                "Sort final",
                "choix",
                obligatoire=True,
                choix=tuple(ref.RegleConservation.SortFinal.choices),
            ),
        ),
    ),
    Rubrique(
        "niveaux",
        "Niveaux de confidentialité",
        "Les rangs sont utilisés par les règles d'accès : seuls le libellé et la description se modifient.",
        ref.NiveauConfidentialite,
        JURIDIQUE,
        (LIBELLE, DESCRIPTION),
        creation=False,
        desactivable=False,
        lecture_seule=("rang",),
        tri=("rang",),
    ),
)
PAR_SLUG = {r.slug: r for r in RUBRIQUES}


# --------------------------------------------------------------------------- #
# Droits
# --------------------------------------------------------------------------- #

def peut_lire(utilisateur):
    return bool(roles.roles_de(utilisateur) & LECTURE)


def peut_ecrire(utilisateur, rubrique):
    return bool(roles.roles_de(utilisateur) & rubrique.ecriture)


def _refuser(request, rubrique, action):
    acteur = request.user if getattr(request.user, "is_authenticated", False) else None
    cible = rubrique.slug if rubrique is not None else "administration"
    journaliser(
        AuditLog.Action.REFUS_ACCES,
        utilisateur=acteur,
        objet_type=f"referentiels.{cible}",
        request=request,
        resultat=AuditLog.Resultat.REFUS,
        nouvelle_valeur={"action_demandee": action},
    )
    raise PermissionDenied("Accès refusé.")


def exiger_lecture(request, rubrique=None):
    if not peut_lire(request.user):
        _refuser(request, rubrique, "CONSULTER_REFERENTIEL")


def exiger_ecriture(request, rubrique, action):
    if not peut_ecrire(request.user, rubrique):
        _refuser(request, rubrique, action)


# --------------------------------------------------------------------------- #
# Lecture
# --------------------------------------------------------------------------- #

def _queryset(rubrique):
    champs_reference = [c.nom for c in rubrique.champs if c.type == "reference"]
    elements = rubrique.modele.objects.all()
    if champs_reference:
        elements = elements.select_related(*champs_reference)
    return elements.order_by(*rubrique.tri)


def _publies_par_statut():
    """Nombre de textes publiés (publication active, niveau public) pour chaque statut."""
    publies = Publication.objects.filter(etat=Publication.Etat.PUBLIE).values("document_id")
    lignes = (
        Document.objects.filter(
            pk__in=publies,
            etat_cycle=Document.EtatCycle.ACTIF,
            niveau_confidentialite__rang=RANG_PUBLIC,
            texte_juridique__statut__isnull=False,
        )
        .order_by()
        .values("texte_juridique__statut")
        .annotate(n=Count("pk"))
        .values_list("texte_juridique__statut", "n")
    )
    return dict(lignes)


def _valeur(instance, champ):
    valeur = getattr(instance, champ.nom)
    if champ.type == "reference":
        return None if valeur is None else {"code": valeur.code, "libelle": valeur.libelle}
    return valeur


def representer(rubrique, instance, impacts=None):
    sortie = {
        "id": instance.pk,
        "code": instance.code,
        "actif": instance.actif,
        "protege": instance.code in rubrique.codes_proteges,
    }
    for champ in rubrique.champs:
        sortie[champ.nom] = _valeur(instance, champ)
    for nom in rubrique.lecture_seule:
        sortie[nom] = getattr(instance, nom)
    if impacts is not None:
        sortie["documents_publies"] = impacts.get(instance.pk, 0)
    return sortie


def representer_un(rubrique, instance):
    impacts = _publies_par_statut() if rubrique.slug == "statuts" else None
    return representer(rubrique, instance, impacts)


def lister(rubrique):
    impacts = _publies_par_statut() if rubrique.slug == "statuts" else None
    return [representer(rubrique, i, impacts) for i in _queryset(rubrique)]


def decrire(rubrique, utilisateur):
    return {
        "slug": rubrique.slug,
        "libelle": rubrique.libelle,
        "description": rubrique.description,
        "peut_modifier": peut_ecrire(utilisateur, rubrique),
        "creation": rubrique.creation,
        "desactivable": rubrique.desactivable,
        "lecture_seule": list(rubrique.lecture_seule),
        "champs": [
            {
                "nom": c.nom,
                "libelle": c.libelle,
                "type": c.type,
                "obligatoire": c.obligatoire,
                "creation_seule": c.creation_seule,
                "une_fois": c.une_fois,
                "choix": [{"valeur": v, "libelle": lib} for v, lib in c.choix],
                "aide": c.aide,
                "sensible": c.sensible,
                "minimum": c.minimum,
                "maximum": c.maximum,
                "longueur": c.longueur,
            }
            for c in rubrique.champs
        ],
    }


def resume(rubrique, utilisateur):
    return {
        "slug": rubrique.slug,
        "libelle": rubrique.libelle,
        "description": rubrique.description,
        "peut_modifier": peut_ecrire(utilisateur, rubrique),
        "nombre": rubrique.modele.objects.count(),
    }


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #

def _champ_drf(rubrique, champ):
    if champ.type == "texte":
        return serializers.CharField(
            max_length=champ.longueur, required=champ.obligatoire, allow_blank=not champ.obligatoire
        )
    if champ.type == "long":
        return serializers.CharField(max_length=champ.longueur, required=False, allow_blank=True)
    if champ.type == "entier":
        return serializers.IntegerField(
            min_value=champ.minimum, max_value=champ.maximum, required=False, allow_null=True
        )
    if champ.type == "booleen":
        return serializers.BooleanField(required=False)
    if champ.type == "choix":
        return serializers.ChoiceField(
            choices=[valeur for valeur, _ in champ.choix], required=champ.obligatoire
        )
    if champ.type == "reference":
        return serializers.SlugRelatedField(
            slug_field="code",
            queryset=rubrique.modele.objects.all(),
            required=False,
            allow_null=True,
        )
    raise ValueError(f"Type de champ inconnu : {champ.type}")


def _serializer(rubrique, champs):
    attributs = {champ.nom: _champ_drf(rubrique, champ) for champ in champs}
    return type(serializers.Serializer)("EntreeReferentiel", (serializers.Serializer,), attributs)


def _motif_refus(cle):
    if cle == "code":
        return "Le code n'est pas modifiable."
    if cle == "actif":
        return "Utilisez les actions Désactiver et Réactiver."
    return "Ce champ n'est pas modifiable."


def _est_descendant(candidat, racine):
    courant, vus = candidat, set()
    while courant is not None and courant.pk not in vus:
        if courant.pk == racine.pk:
            return True
        vus.add(courant.pk)
        courant = courant.parent
    return False


def _regles(rubrique, donnees, instance, erreurs):
    if any(c.nom == "parent" for c in rubrique.champs) and "parent" in donnees:
        parent = donnees["parent"]
        if parent is not None:
            if instance is not None and (
                parent.pk == instance.pk or _est_descendant(parent, instance)
            ):
                erreurs["parent"] = [
                    "Un élément ne peut pas dépendre de lui-même ni de l'un de ses descendants."
                ]
            elif not parent.actif:
                erreurs["parent"] = ["Le parent est désactivé."]

    if rubrique.slug == "services" and ("niveau" in donnees or "parent" in donnees):
        niveau = donnees.get("niveau", instance.niveau if instance else None)
        parent = donnees["parent"] if "parent" in donnees else (instance.parent if instance else None)
        if niveau == Service.Niveau.DIRECTION and parent is not None:
            erreurs["parent"] = ["Une direction n'a pas de parent."]

    if rubrique.slug == "types-relation" and donnees.get("inverse") is not None:
        inverse = donnees["inverse"]
        if instance is not None and inverse.pk == instance.pk:
            erreurs["inverse"] = ["Un type de relation ne peut pas être son propre inverse."]
        elif inverse.inverse_id is not None and (
            instance is None or inverse.inverse_id != instance.pk
        ):
            erreurs["inverse"] = ["Ce type de relation a déjà un inverse."]


def valider(rubrique, brut, instance=None):
    """Valide une création (instance=None) ou une modification. Lève ValidationError (HTTP 400)."""
    if not isinstance(brut, Mapping):
        raise ErreurAdministration("Format de requête invalide.")

    creation = instance is None
    autorises = []
    for champ in rubrique.champs:
        if creation:
            autorises.append(champ)
        elif champ.creation_seule:
            continue
        elif champ.une_fois and getattr(instance, champ.nom) is not None:
            continue
        else:
            autorises.append(champ)
    noms = {c.nom for c in autorises}

    erreurs = {}
    for cle in brut:
        if cle in noms or (creation and cle == "code"):
            continue
        erreurs.setdefault(cle, []).append(_motif_refus(cle))

    entree = _serializer(rubrique, autorises)(
        data={cle: valeur for cle, valeur in brut.items() if cle in noms}, partial=not creation
    )
    valide = entree.is_valid()
    if not valide:
        for cle, messages in entree.errors.items():
            erreurs.setdefault(cle, []).extend(str(m) for m in messages)
    donnees = dict(entree.validated_data) if valide else {}

    if creation:
        code = brut.get("code")
        if not isinstance(code, str) or not code.strip():
            erreurs.setdefault("code", []).append("Le code est obligatoire.")
        else:
            code = code.strip()
            if len(code) > 50 or not CODE_VALIDE.match(code):
                erreurs.setdefault("code", []).append(
                    "Le code (50 caractères au plus) ne contient que des lettres, des chiffres, "
                    "des tirets, des points et des soulignés."
                )
            elif rubrique.modele.objects.filter(code__iexact=code).exists():
                erreurs.setdefault("code", []).append("Ce code existe déjà.")
            else:
                donnees["code"] = code

    if not erreurs:
        _regles(rubrique, donnees, instance, erreurs)
    if erreurs:
        raise serializers.ValidationError(erreurs)
    return donnees


# --------------------------------------------------------------------------- #
# Écriture (toujours journalisée)
# --------------------------------------------------------------------------- #

def instantane(rubrique, instance):
    sortie = {"code": instance.code, "actif": instance.actif}
    for champ in rubrique.champs:
        valeur = getattr(instance, champ.nom)
        if champ.type == "reference":
            valeur = None if valeur is None else valeur.code
        sortie[champ.nom] = valeur
    return sortie


def _affecter(rubrique, instance, donnees):
    for champ in rubrique.champs:
        if champ.nom not in donnees:
            continue
        valeur = donnees[champ.nom]
        if (
            valeur is None
            and champ.type == "entier"
            and not rubrique.modele._meta.get_field(champ.nom).null
        ):
            continue  # colonne obligatoire : on garde la valeur actuelle ou par défaut
        setattr(instance, champ.nom, valeur)


def _apparier(utilisateur, rubrique, instance, request):
    """Quand un type de relation reçoit un inverse, l'inverse reçoit ce type en retour."""
    if rubrique.slug != "types-relation" or instance.inverse_id is None:
        return
    autre = instance.inverse
    if autre.inverse_id is None:
        autre.inverse = instance
        autre.save(update_fields=["inverse"])
        journaliser(
            AuditLog.Action.MODIFICATION,
            utilisateur=utilisateur,
            objet=autre,
            request=request,
            ancienne_valeur={"inverse": None},
            nouvelle_valeur={"inverse": instance.code},
        )


def creer(utilisateur, rubrique, donnees, request=None):
    if not rubrique.creation:
        raise ErreurAdministration("Ce référentiel ne permet pas de créer d'élément.")
    instance = rubrique.modele(code=donnees["code"])
    _affecter(rubrique, instance, donnees)
    try:
        with transaction.atomic():
            instance.save()
            journaliser(
                AuditLog.Action.CREATION,
                utilisateur=utilisateur,
                objet=instance,
                request=request,
                nouvelle_valeur=instantane(rubrique, instance),
            )
            _apparier(utilisateur, rubrique, instance, request)
    except IntegrityError as erreur:
        raise ErreurAdministration("Ce code existe déjà.") from erreur
    return instance


def modifier(utilisateur, rubrique, instance, donnees, request=None):
    """Renvoie la liste des champs réellement modifiés (vide : rien n'est écrit ni journalisé)."""
    avant = instantane(rubrique, instance)
    _affecter(rubrique, instance, donnees)
    apres = instantane(rubrique, instance)
    noms = {c.nom for c in rubrique.champs}
    modifies = [n for n in apres if n in noms and apres[n] != avant[n]]
    if not modifies:
        return []

    ancienne = {n: avant[n] for n in modifies}
    nouvelle = {n: apres[n] for n in modifies}
    if rubrique.slug == "statuts" and "autorise_publication" in modifies:
        # Trace de l'effet réel du changement sur le portail public.
        nouvelle["documents_publies_concernes"] = _publies_par_statut().get(instance.pk, 0)

    with transaction.atomic():
        instance.save(update_fields=modifies)
        journaliser(
            AuditLog.Action.MODIFICATION,
            utilisateur=utilisateur,
            objet=instance,
            request=request,
            ancienne_valeur=ancienne,
            nouvelle_valeur=nouvelle,
        )
        _apparier(utilisateur, rubrique, instance, request)
    return modifies


def changer_activation(utilisateur, rubrique, instance, actif, request=None):
    if instance.actif == actif:
        return instance

    if not actif:
        if not rubrique.desactivable:
            raise ErreurAdministration("Ce référentiel ne peut pas être désactivé.")
        if instance.code in rubrique.codes_proteges:
            raise ErreurAdministration(
                "Ce code est utilisé par le système : cet élément ne peut pas être désactivé."
            )
        enfants = getattr(instance, "enfants", None)
        if enfants is not None and enfants.filter(actif=True).exists():
            raise ErreurAdministration("Désactivez d'abord les éléments rattachés à celui-ci.")
        if rubrique.slug == "services" and instance.utilisateurs.filter(is_active=True).exists():
            raise ErreurAdministration(
                "Des comptes actifs sont rattachés à ce service : changez leur service avant de le désactiver."
            )
    else:
        parent = getattr(instance, "parent", None)
        if parent is not None and not parent.actif:
            raise ErreurAdministration("Réactivez d'abord l'élément parent.")

    with transaction.atomic():
        instance.actif = actif
        instance.save(update_fields=["actif"])
        journaliser(
            AuditLog.Action.MODIFICATION,
            utilisateur=utilisateur,
            objet=instance,
            request=request,
            ancienne_valeur={"actif": not actif},
            nouvelle_valeur={"actif": actif},
        )
    return instance