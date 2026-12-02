"""Circuit de validation juridique (cahier des charges §7, §15, §39).

Brouillon -> Préparation -> Vérification juridique -> Validation -> Publication, avec un retour
pour correction. Principes appliqués ici :

- séparation des responsabilités : seul le responsable du Service juridique valide et publie ;
- la validation (version + statut juridique) n'est pas une étape : elle s'effectue pendant
  l'étape « Validation », avant la publication (c'est ce qu'exige la politique d'accès) ;
- chaque transition est écrite dans le journal du workflow (en ajout seul) et dans l'audit ;
- les règles de la base (triggers) restent le dernier contrôle : leurs messages sont traduits
  en erreurs lisibles.
"""

from dataclasses import dataclass
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts import policy, roles
from apps.accounts.controle import exiger_acces
from apps.accounts.policy import ETATS_MODIFIABLES, Action
from apps.audit.models import AuditLog
from apps.audit.services import journaliser
from apps.ged.models import Document
from apps.juridique.models import StatutHistorique, TexteJuridique
from apps.referentiels.codes import code_document, generer_code
from apps.notifications.evenements import declencher
from apps.publication.models import Publication

from .models import WorkflowInstance, WorkflowTransition

Etat = WorkflowInstance.Etat

JURIDIQUES = frozenset({roles.AGENT_JURIDIQUE, roles.RESPONSABLE_JURIDIQUE})
RESPONSABLE = frozenset({roles.RESPONSABLE_JURIDIQUE})
LIMITE_FILE = 30

ETAPES = [
    (Etat.BROUILLON, "Brouillon"),
    (Etat.PREPARATION, "Préparation"),
    (Etat.VERIFICATION, "Vérification juridique"),
    (Etat.VALIDATION, "Validation"),
    (Etat.PUBLIE, "Publication"),
]
ETAPES_STANDARD = [
    (Etat.BROUILLON, "Brouillon"),
    (Etat.PREPARATION, "Préparation"),
    (Etat.VALIDATION, "Validation"),
    (Etat.PUBLIE, "Publication"),
]
POSITIONS = {
    Etat.BROUILLON: 0,
    Etat.PREPARATION: 1,
    Etat.RETOUR_CORRECTION: 1,
    Etat.VERIFICATION: 2,
    Etat.VALIDATION: 3,
    Etat.PUBLIE: 4,
    Etat.SUSPENDU: 4,
    Etat.RETIRE: 4,
}
POSITIONS_STANDARD = {
    Etat.BROUILLON: 0,
    Etat.PREPARATION: 1,
    Etat.RETOUR_CORRECTION: 1,
    Etat.VALIDATION: 2,
    Etat.PUBLIE: 3,
    Etat.SUSPENDU: 3,
    Etat.RETIRE: 3,
}
ALERTES = frozenset({Etat.RETOUR_CORRECTION, Etat.SUSPENDU, Etat.RETIRE})


class ErreurWorkflow(Exception):
    """Action impossible dans l'état actuel du texte (message destiné à l'utilisateur)."""


def _e(*etats):
    return frozenset(etats)


@dataclass(frozen=True)
class Transition:
    code: str
    libelle: str
    departs: frozenset
    arrivee: str | None  # None : l'étape ne change pas (validation de la version)
    roles: frozenset
    audit: str
    ton: str = "primaire"
    motif_obligatoire: bool = False
    confirmer: bool = False
    invite: str = ""


_A = AuditLog.Action
STANDARD_ROLES = frozenset({roles.AGENT_APMF, roles.RESPONSABLE_JURIDIQUE})

# Circuit juridique existant : conservé avec ses cinq étapes.
TRANSITIONS = (
    Transition("preparer", "Commencer la préparation", _e(Etat.BROUILLON), Etat.PREPARATION, JURIDIQUES, _A.MODIFICATION),
    Transition(
        "soumettre", "Envoyer en vérification juridique", _e(Etat.PREPARATION), Etat.VERIFICATION,
        JURIDIQUES, _A.MODIFICATION, confirmer=True,
        invite="La fiche et le document ne seront plus modifiables pendant la vérification.",
    ),
    Transition(
        "verifier", "Terminer la vérification", _e(Etat.VERIFICATION), Etat.VALIDATION,
        JURIDIQUES, _A.MODIFICATION, confirmer=True,
        invite="Le texte sera transmis au responsable du Service juridique pour validation.",
    ),
    Transition(
        "retourner", "Retourner pour correction", _e(Etat.VERIFICATION), Etat.RETOUR_CORRECTION,
        JURIDIQUES, _A.REJET, ton="secondaire", motif_obligatoire=True,
    ),
    Transition(
        "retourner", "Retourner pour correction", _e(Etat.VALIDATION), Etat.RETOUR_CORRECTION,
        RESPONSABLE, _A.REJET, ton="secondaire", motif_obligatoire=True,
    ),
    Transition(
        "reprendre", "Reprendre la préparation", _e(Etat.RETOUR_CORRECTION, Etat.RETIRE),
        Etat.PREPARATION, JURIDIQUES, _A.MODIFICATION, ton="secondaire",
    ),
    Transition(
        "valider", "Valider le texte", _e(Etat.VALIDATION), None, RESPONSABLE, _A.VALIDATION,
        confirmer=True,
        invite="Vous attestez la version du document et le statut juridique proposé. "
        "Votre nom et la date seront conservés.",
    ),
    Transition(
        "publier", "Publier sur le portail public", _e(Etat.VALIDATION), Etat.PUBLIE, RESPONSABLE,
        _A.PUBLICATION, confirmer=True,
        invite="Le texte deviendra consultable par le public, sans compte.",
    ),
    Transition(
        "suspendre", "Suspendre la publication", _e(Etat.PUBLIE), Etat.SUSPENDU, RESPONSABLE,
        _A.RETRAIT_PUBLICATION, ton="danger", motif_obligatoire=True,
    ),
    Transition(
        "lever", "Lever la suspension", _e(Etat.SUSPENDU), Etat.PUBLIE, RESPONSABLE,
        _A.PUBLICATION, ton="secondaire", confirmer=True,
        invite="Le texte redeviendra consultable par le public.",
    ),
    Transition(
        "retirer", "Retirer de la publication", _e(Etat.PUBLIE, Etat.SUSPENDU), Etat.RETIRE,
        RESPONSABLE, _A.RETRAIT_PUBLICATION, ton="danger", motif_obligatoire=True,
    ),
)

# Circuit GED standard : aucune étape de vérification juridique ni fiche obligatoire.
TRANSITIONS_STANDARD = (
    Transition(
        "preparer", "Commencer la préparation", _e(Etat.BROUILLON), Etat.PREPARATION,
        STANDARD_ROLES, _A.MODIFICATION,
    ),
    Transition(
        "soumettre", "Transmettre au responsable juridique", _e(Etat.PREPARATION),
        Etat.VALIDATION, STANDARD_ROLES, _A.MODIFICATION, confirmer=True,
        invite="Le document sera transmis au responsable juridique pour validation.",
    ),
    Transition(
        "retourner", "Retourner pour correction", _e(Etat.VALIDATION),
        Etat.RETOUR_CORRECTION, RESPONSABLE, _A.REJET,
        ton="secondaire", motif_obligatoire=True,
    ),
    Transition(
        "reprendre", "Reprendre la préparation", _e(Etat.RETOUR_CORRECTION, Etat.RETIRE),
        Etat.PREPARATION, STANDARD_ROLES, _A.MODIFICATION, ton="secondaire",
    ),
    Transition(
        "valider", "Valider le document", _e(Etat.VALIDATION), None,
        RESPONSABLE, _A.VALIDATION, confirmer=True,
        invite="Vous attestez la dernière version du document. Votre nom et la date seront conservés.",
    ),
    Transition(
        "publier", "Publier sur le portail public", _e(Etat.VALIDATION), Etat.PUBLIE,
        RESPONSABLE, _A.PUBLICATION, confirmer=True,
        invite="Le document deviendra consultable par le public, sans compte.",
    ),
    *tuple(t for t in TRANSITIONS if t.code in {"suspendre", "lever", "retirer"}),
)

CODES = frozenset(t.code for t in (*TRANSITIONS, *TRANSITIONS_STANDARD))


def _transitions_pour(document):
    return TRANSITIONS if document.est_juridique else TRANSITIONS_STANDARD


# --------------------------------------------------------------------------- #
# Outils
# --------------------------------------------------------------------------- #
def _message_base(erreur):
    lignes = str(erreur).strip().splitlines()
    return lignes[0] if lignes else "Opération refusée par les règles de la base de données."


def _refuser(utilisateur, document, code, request):
    journaliser(
        AuditLog.Action.REFUS_ACCES,
        utilisateur=utilisateur,
        objet=document,
        request=request,
        resultat=AuditLog.Resultat.REFUS,
        nouvelle_valeur={"action_demandee": f"WORKFLOW_{code.upper()}"},
    )
    raise PermissionDenied("Accès refusé.")


def _etat_implicite(document):
    """Un texte sans instance de workflow : l'état se déduit de sa dernière publication."""
    derniere = Publication.objects.filter(document=document).order_by("-date_publication", "-id").first()
    return Etat(derniere.etat) if derniere else Etat.BROUILLON


def _etat_effectif(document, instance):
    return instance.etat if instance else _etat_implicite(document)


def _instance(document, utilisateur, verrou=False):
    requete = WorkflowInstance.objects.filter(document=document)
    if verrou:
        requete = requete.select_for_update()
    instance = requete.first()
    definition = (
        WorkflowInstance.Definition.JURIDIQUE
        if document.est_juridique
        else WorkflowInstance.Definition.GED_STANDARD
    )
    if instance is None:
        etat = _etat_implicite(document)
        instance = WorkflowInstance.objects.create(
            document=document,
            cree_par=utilisateur,
            etat=etat,
            definition=definition,
        )
        WorkflowTransition.objects.create(
            instance=instance,
            etat_depart="",
            etat_arrivee=etat,
            acteur=utilisateur,
            commentaire="Ouverture du circuit de validation.",
        )
    elif instance.definition != definition:
        instance.definition = definition
        instance.save(update_fields=["definition", "updated_at"])
    return instance

def _garde(utilisateur, action, document):
    if not policy.peut(utilisateur, action, document):
        raise ErreurWorkflow(
            "La politique d'accès n'autorise pas cette action dans l'état actuel du texte."
        )


def lacunes_fiche(texte, avec_statut=False):
    """Éléments manquants pour passer une étape (mêmes minima que le trigger de publication)."""
    if texte is None:
        return ["fiche juridique à créer"]
    manques = []
    if not (texte.numero or "").strip():
        manques.append("numéro")
    if not (texte.titre_officiel or "").strip():
        manques.append("titre officiel")
    if texte.date_texte is None:
        manques.append("date du texte")
    if texte.autorite_id is None:
        manques.append("autorité émettrice")
    if not (texte.source or "").strip():
        manques.append("source")
    if avec_statut and texte.statut_id is None:
        manques.append("statut juridique")
    return manques


def _phrase_lacunes(manques):
    return "Fiche juridique incomplète : " + ", ".join(manques) + "."


def _dernier_statut_valide(texte):
    return (
        StatutHistorique.objects.filter(texte=texte, valide_par__isnull=False)
        .order_by("-date_effet_debut", "-id")
        .first()
    )


def _validation_en_attente(document, texte):
    """Vrai tant que la dernière version (et, pour le juridique, le statut) n'est pas validée."""
    derniere = document.versions.order_by("-numero").first()
    if derniere is None:
        return True
    if derniere.statut != "VALIDEE" or document.version_courante_id != derniere.pk:
        return True
    if not document.est_juridique:
        return False
    if texte is None or texte.statut_id is None:
        return True
    valide = _dernier_statut_valide(texte)
    return valide is None or valide.statut_id != texte.statut_id

def _appliquer_statut(texte, utilisateur):
    """Inscrit le statut proposé dans l'historique validé (période close sans chevauchement)."""
    aujourdhui = timezone.localdate()
    dernier = _dernier_statut_valide(texte)
    if dernier is not None and dernier.statut_id == texte.statut_id:
        return
    if dernier is None:
        debut = texte.date_entree_vigueur or texte.date_texte or aujourdhui
    else:
        debut = max(aujourdhui, dernier.date_effet_debut + timedelta(days=1))
        if dernier.date_effet_fin is None or dernier.date_effet_fin >= debut:
            StatutHistorique.objects.filter(pk=dernier.pk).update(
                date_effet_fin=debut - timedelta(days=1)
            )
    StatutHistorique.objects.create(
        texte=texte,
        statut=texte.statut,
        date_effet_debut=debut,
        propose_par=texte.cree_par,
        valide_par=utilisateur,
        date_validation=timezone.now(),
        motif="Validation du Service juridique",
    )


def _publication_active(document):
    return (
        Publication.objects.select_for_update()
        .filter(document=document, etat__in=[Publication.Etat.PUBLIE, Publication.Etat.SUSPENDU])
        .first()
    )


# --------------------------------------------------------------------------- #
# Effets propres à chaque action
# --------------------------------------------------------------------------- #

def _informations_complementaires_enregistrees(document):
    """Verifie que le formulaire standard a ete enregistre."""
    metadonnees = document.metadonnees_ext

    return (
        isinstance(metadonnees, dict)
        and isinstance(metadonnees.get("informations_complementaires"), dict)
    )


def _effet_soumettre(document, texte, utilisateur, commentaire):
    if not document.est_juridique:
        if not _informations_complementaires_enregistrees(document):
            raise ErreurWorkflow(
                "Enregistrez d'abord les informations compl\u00e9mentaires du document "
                "avant de le transmettre au Responsable juridique."
            )
        return

    manques = lacunes_fiche(texte)
    if manques:
        raise ErreurWorkflow(_phrase_lacunes(manques))
def _effet_verifier(document, texte, utilisateur, commentaire):
    if texte is None:
        raise ErreurWorkflow("La fiche juridique doit exister avant la vérification.")
    TexteJuridique.objects.filter(pk=texte.pk).update(
        verifie_par=utilisateur, date_derniere_verification=timezone.localdate()
    )


def _effet_valider(document, texte, utilisateur, commentaire):
    _garde(utilisateur, Action.VALIDER, document)
    if document.est_juridique:
        manques = lacunes_fiche(texte, avec_statut=True)
        if manques:
            raise ErreurWorkflow(_phrase_lacunes(manques))

    derniere = document.versions.select_for_update().order_by("-numero").first()
    if derniere is None:
        raise ErreurWorkflow("Aucune version à valider.")
    if derniere.statut != "VALIDEE":
        type(derniere).objects.filter(pk=derniere.pk).update(
            statut="VALIDEE", date_validation=timezone.now(), validateur=utilisateur
        )
    if document.version_courante_id != derniere.pk:
        document.version_courante = derniere
        document.save(update_fields=["version_courante", "updated_at"])

    # Statut, historique et version originale juridique restent réservés aux textes.
    if document.est_juridique and texte is not None:
        if texte.version_originale_id is None:
            originale = document.versions.filter(est_original=True).first()
            if originale is not None:
                TexteJuridique.objects.filter(pk=texte.pk).update(version_originale=originale)
        _appliquer_statut(texte, utilisateur)

def _effet_publier(document, texte, utilisateur, commentaire):
    if _validation_en_attente(document, texte):
        raise ErreurWorkflow("Validez d'abord la dernière version du document.")

    if document.est_juridique:
        if texte is None or texte.statut is None or not texte.statut.autorise_publication:
            statut = texte.statut.libelle if texte is not None and texte.statut else "non défini"
            raise ErreurWorkflow(
                f"Le statut juridique « {statut} » n'autorise pas la publication."
            )

    if document.niveau_confidentialite.rang != policy.RANG_PUBLIC:
        raise ErreurWorkflow(
            "Le niveau de confidentialité doit être « Public » pour apparaître sur le portail."
        )
    _garde(utilisateur, Action.PUBLIER, document)
    Publication.objects.create(
        document=document, version=document.version_courante, publie_par=utilisateur
    )

def _effet_suspendre(document, texte, utilisateur, commentaire):
    _garde(utilisateur, Action.RETIRER_PUBLICATION, document)
    publication = _publication_active(document)
    if publication is None or publication.etat != Publication.Etat.PUBLIE:
        raise ErreurWorkflow("Aucune publication active à suspendre.")
    Publication.objects.filter(pk=publication.pk).update(
        etat=Publication.Etat.SUSPENDU,
        retire_par=utilisateur,
        date_retrait=timezone.now(),
        motif_retrait=commentaire,
    )


def _effet_lever(document, texte, utilisateur, commentaire):
    _garde(utilisateur, Action.RETIRER_PUBLICATION, document)
    publication = _publication_active(document)
    if publication is None or publication.etat != Publication.Etat.SUSPENDU:
        raise ErreurWorkflow("Aucune publication suspendue.")
    Publication.objects.filter(pk=publication.pk).update(
        etat=Publication.Etat.PUBLIE, retire_par=None, date_retrait=None, motif_retrait=""
    )


def _effet_retirer(document, texte, utilisateur, commentaire):
    _garde(utilisateur, Action.RETIRER_PUBLICATION, document)
    publication = _publication_active(document)
    if publication is None:
        raise ErreurWorkflow("Aucune publication active à retirer.")
    Publication.objects.filter(pk=publication.pk).update(
        etat=Publication.Etat.RETIRE,
        retire_par=utilisateur,
        date_retrait=timezone.now(),
        motif_retrait=commentaire,
    )


EFFETS = {
    "soumettre": _effet_soumettre,
    "verifier": _effet_verifier,
    "valider": _effet_valider,
    "publier": _effet_publier,
    "suspendre": _effet_suspendre,
    "lever": _effet_lever,
    "retirer": _effet_retirer,
}


# --------------------------------------------------------------------------- #
# Application d'une action
# --------------------------------------------------------------------------- #
def appliquer(code, document, utilisateur, commentaire="", request=None):
    """Exécute une action du circuit juridique ou GED standard."""
    commentaire = (commentaire or "").strip()
    candidates = [t for t in _transitions_pour(document) if t.code == code]
    if not candidates:
        raise ErreurWorkflow("Action inconnue ou indisponible pour ce type de document.")

    # Contrôle des droits hors transaction : le refus est ainsi conservé dans l'audit.
    mes_roles = roles.roles_de(utilisateur)
    if not any(mes_roles & t.roles for t in candidates):
        _refuser(utilisateur, document, code, request)
    instance = WorkflowInstance.objects.filter(document=document).first()
    etat = _etat_effectif(document, instance)
    transition = next((t for t in candidates if etat in t.departs), None)
    if transition is not None and not (mes_roles & transition.roles):
        _refuser(utilisateur, document, code, request)
    if transition is None:
        raise ErreurWorkflow(f"Cette action n'est pas possible à l'étape « {Etat(etat).label} ».")
    if (
        not document.est_juridique
        and code == "reprendre"
        and policy.niveau_acces(utilisateur, document) < policy.ECRITURE
    ):
        _refuser(utilisateur, document, code, request)
    if transition.motif_obligatoire and not commentaire:
        raise ErreurWorkflow("Un motif est obligatoire pour cette action.")

    try:
        with transaction.atomic():
            _executer(transition, document.pk, utilisateur, commentaire, request)
            declencher(transition.code, document, utilisateur, commentaire)
    except IntegrityError as erreur:
        raise ErreurWorkflow(_message_base(erreur)) from erreur

def _executer(transition, document_id, utilisateur, commentaire, request):
    document = Document.objects.select_for_update().get(pk=document_id)
    instance = _instance(document, utilisateur, verrou=True)
    if instance.etat not in transition.departs:
        raise ErreurWorkflow("L'état du document a changé : actualisez la page.")

    # Les actions de préparation d'un document standard exigent un droit d'écriture.
    if not document.est_juridique and transition.code in {"preparer", "soumettre"}:
        exiger_acces(utilisateur, Action.MODIFIER, document, request=request)
    if not document.est_juridique and transition.code == "retourner":
        exiger_acces(utilisateur, Action.VALIDER, document, request=request)

    texte = TexteJuridique.objects.select_related("statut").filter(document=document).first()
    effet = EFFETS.get(transition.code)
    if effet is not None:
        effet(document, texte, utilisateur, commentaire)

    ancien = instance.etat
    nouveau = transition.arrivee or ancien
    if transition.arrivee is not None:
        instance.etat = transition.arrivee
        instance.save(update_fields=["etat", "updated_at"])
        WorkflowTransition.objects.create(
            instance=instance,
            etat_depart=ancien,
            etat_arrivee=transition.arrivee,
            acteur=utilisateur,
            commentaire=commentaire,
        )
    journaliser(
        transition.audit,
        utilisateur=utilisateur,
        objet=document,
        request=request,
        nouvelle_valeur={
            "workflow": transition.code,
            "definition": instance.definition,
            "de": ancien,
            "vers": nouveau,
            "commentaire": commentaire,
        },
    )

# --------------------------------------------------------------------------- #
# Fiche juridique
# --------------------------------------------------------------------------- #
def _vers_json(valeur):
    """Convertit référentiels et dates en valeurs compatibles avec JSONField."""
    if valeur is None or isinstance(valeur, (str, int, float, bool)):
        return valeur
    code = getattr(valeur, "code", None)
    if code is not None:
        return code
    isoformat = getattr(valeur, "isoformat", None)
    if callable(isoformat):
        return isoformat()
    return str(valeur)


def _stocker_code_complementaire(document, code):
    """Conserve le code dans le JSON existant sans écraser les autres métadonnées."""
    metadonnees = dict(document.metadonnees_ext or {})
    informations = dict(
        metadonnees.get("informations_complementaires") or {}
    )

    if code:
        informations["code"] = code
    else:
        informations.pop("code", None)

    metadonnees["informations_complementaires"] = informations
    document.metadonnees_ext = metadonnees
    document.save(update_fields=["metadonnees_ext", "updated_at"])


def enregistrer_fiche(
    document,
    utilisateur,
    donnees,
    request=None,
    niveau_confidentialite=None,
):
    """Enregistre les informations juridiques ou les informations complémentaires GED."""
    document = Document.objects.select_related("niveau_confidentialite").get(pk=document.pk)
    instance = WorkflowInstance.objects.filter(document=document).first()
    etat = _etat_effectif(document, instance)
    if niveau_confidentialite is not None:
        if etat != Etat.RETOUR_CORRECTION:
            raise ErreurWorkflow(
                "Le niveau de confidentialite ne peut etre modifie que pendant un retour pour correction."
            )
        if niveau_confidentialite.rang != policy.RANG_PUBLIC:
            raise ErreurWorkflow(
                "Pour publier ce document, selectionnez le niveau de confidentialite Public."
            )
    if etat not in ETATS_MODIFIABLES:
        raise ErreurWorkflow(f"Les informations ne sont pas modifiables à l'étape « {Etat(etat).label} ».")
    exiger_acces(utilisateur, Action.MODIFIER, document, request=request)

    if document.est_juridique:
        if not (roles.roles_de(utilisateur) & JURIDIQUES):
            _refuser(utilisateur, document, "fiche", request)
        try:
            with transaction.atomic():
                _instance(document, utilisateur, verrou=True)
                texte = TexteJuridique.objects.select_for_update().filter(document=document).first()
                cree = texte is None
                if cree:
                    texte = TexteJuridique(document=document, cree_par=utilisateur)
                for champ, valeur in donnees.items():
                    setattr(texte, champ, valeur)
                texte.save()

                document_verrouille = Document.objects.select_for_update().select_related(
                    "niveau_confidentialite"
                ).get(pk=document.pk)
                niveau_ancien = document_verrouille.niveau_confidentialite.code
                if niveau_confidentialite is not None:
                    document_verrouille.niveau_confidentialite = niveau_confidentialite
                    document_verrouille.save(
                        update_fields=["niveau_confidentialite", "updated_at"]
                    )
                code = generer_code(
                    texte.type_texte,
                    texte.numero,
                    texte.annee,
                    texte.date_texte,
                )
                _stocker_code_complementaire(document_verrouille, code)

                journaliser(
                    AuditLog.Action.CREATION if cree else AuditLog.Action.MODIFICATION_METADONNEES,
                    utilisateur=utilisateur,
                    objet=document_verrouille,
                    request=request,
                    ancienne_valeur={"niveau_confidentialite": niveau_ancien},
                    nouvelle_valeur={
                        "fiche_juridique": sorted(donnees),
                        "code": code,
                        "niveau_confidentialite": document_verrouille.niveau_confidentialite.code,
                    },
                )
        except IntegrityError as erreur:
            raise ErreurWorkflow(_message_base(erreur)) from erreur
        return texte

    # Pas de TexteJuridique pour un document standard : on conserve les champs
    # dans un espace dédié de metadonnees_ext, sans écraser les autres métadonnées.
    try:
        with transaction.atomic():
            _instance(document, utilisateur, verrou=True)
            document = Document.objects.select_for_update().select_related(
                "niveau_confidentialite"
            ).get(pk=document.pk)
            niveau_ancien = document.niveau_confidentialite.code
            if niveau_confidentialite is not None:
                document.niveau_confidentialite = niveau_confidentialite
            metadonnees = dict(document.metadonnees_ext or {})
            existe = "informations_complementaires" in metadonnees
            precedentes = dict(metadonnees.get("informations_complementaires") or {})
            suivantes = dict(precedentes)
            suivantes.update({cle: _vers_json(valeur) for cle, valeur in donnees.items()})

            code = generer_code(
                suivantes.get("type_texte"),
                suivantes.get("numero"),
                suivantes.get("annee"),
                suivantes.get("date_texte"),
            )

            if code:
                suivantes["code"] = code
            else:
                suivantes.pop("code", None)

            metadonnees["informations_complementaires"] = suivantes
            document.metadonnees_ext = metadonnees
            champs_a_sauver = ["metadonnees_ext", "updated_at"]
            if niveau_confidentialite is not None:
                champs_a_sauver.append("niveau_confidentialite")
            document.save(update_fields=champs_a_sauver)
            journaliser(
                AuditLog.Action.MODIFICATION_METADONNEES if existe else AuditLog.Action.CREATION,
                utilisateur=utilisateur,
                objet=document,
                request=request,
                ancienne_valeur={
                    "informations_complementaires": sorted(precedentes),
                    "niveau_confidentialite": niveau_ancien,
                },
                nouvelle_valeur={
                    "informations_complementaires": sorted(suivantes),
                    "niveau_confidentialite": document.niveau_confidentialite.code,
                },
            )
    except IntegrityError as erreur:
        raise ErreurWorkflow(_message_base(erreur)) from erreur
    return document

def _code(valeur):
    return valeur.code if valeur is not None else None


def representer_fiche(document, utilisateur):
    instance = WorkflowInstance.objects.filter(document=document).first()
    etat = _etat_effectif(document, instance)

    if not document.est_juridique:
        # L'appelant peut fournir une instance Django antérieure à l'enregistrement
        # des métadonnées complémentaires : relire le JSONField avant représentation.
        document.refresh_from_db(fields=["metadonnees_ext"])
        metadonnees = document.metadonnees_ext if isinstance(document.metadonnees_ext, dict) else {}
        existe = "informations_complementaires" in metadonnees
        stockees = metadonnees.get("informations_complementaires") or {}
        champs = (
            "type_texte", "numero", "annee", "titre_officiel", "objet", "date_texte",
            "date_publication", "date_entree_vigueur", "autorite", "domaine", "langue",
            "source", "reference_publication", "statut",
        )
        fiche = {champ: stockees.get(champ) for champ in champs} if existe else None
        if fiche is not None:
            # Le formulaire React reçoit toujours des chaînes pour ses champs texte,
            # même lorsqu'une sauvegarde partielle ne les a pas encore renseignés.
            for champ in ("numero", "titre_officiel", "objet", "source", "reference_publication"):
                fiche[champ] = fiche.get(champ) or ""
            fiche["code"] = stockees.get("code") or generer_code(
                stockees.get("type_texte"),
                stockees.get("numero"),
                stockees.get("annee"),
                stockees.get("date_texte"),
            )
            fiche["date_derniere_verification"] = None
            fiche["verifie_par"] = None
        modifiable = bool(
            etat in ETATS_MODIFIABLES
            and document.etat_cycle == Document.EtatCycle.ACTIF
            and policy.peut(utilisateur, Action.MODIFIER, document)
        )
        return {
            "est_juridique": False,
            "existe": existe,
            "modifiable": modifiable,
            "fiche": fiche,
        }

    texte = (
        TexteJuridique.objects.select_related(
            "type_texte", "autorite", "domaine", "langue", "statut", "verifie_par"
        )
        .filter(document=document)
        .first()
    )
    mes_roles = roles.roles_de(utilisateur)
    modifiable = bool(
        (mes_roles & JURIDIQUES)
        and etat in ETATS_MODIFIABLES
        and document.etat_cycle == Document.EtatCycle.ACTIF
        and policy.peut(utilisateur, Action.MODIFIER, document)
    )
    fiche = None
    if texte is not None:
        fiche = {
            "type_texte": _code(texte.type_texte),
            "numero": texte.numero,
            "annee": texte.annee,
            "code": code_document(document) or generer_code(
                texte.type_texte,
                texte.numero,
                texte.annee,
                texte.date_texte,
            ),
            "titre_officiel": texte.titre_officiel,
            "objet": texte.objet,
            "date_texte": texte.date_texte,
            "date_publication": texte.date_publication,
            "date_entree_vigueur": texte.date_entree_vigueur,
            "autorite": _code(texte.autorite),
            "domaine": _code(texte.domaine),
            "langue": _code(texte.langue),
            "source": texte.source,
            "reference_publication": texte.reference_publication,
            "statut": _code(texte.statut),
            "date_derniere_verification": texte.date_derniere_verification,
            "verifie_par": texte.verifie_par.username if texte.verifie_par_id else None,
        }
    return {
        "est_juridique": True,
        "existe": texte is not None,
        "modifiable": modifiable,
        "fiche": fiche,
    }

# --------------------------------------------------------------------------- #
# État du circuit pour l'interface
# --------------------------------------------------------------------------- #
def _actions(document, utilisateur, etat, texte, en_attente):
    mes_roles = roles.roles_de(utilisateur)
    liste = []
    for transition in _transitions_pour(document):
        if etat not in transition.departs or not (mes_roles & transition.roles):
            continue
        if not document.est_juridique:
            if transition.code in {"preparer", "soumettre"} and not policy.peut(
                utilisateur, Action.MODIFIER, document
            ):
                continue
            if transition.code == "reprendre" and policy.niveau_acces(
                utilisateur, document
            ) < policy.ECRITURE:
                continue
            if transition.code == "retourner" and not policy.peut(
                utilisateur, Action.VALIDER, document
            ):
                continue
        if transition.code == "valider" and not en_attente:
            continue
        if transition.code == "publier" and en_attente:
            continue
        bloquee, raison = False, ""
        if document.est_juridique and transition.code == "soumettre":
            manques = lacunes_fiche(texte)
            if manques:
                bloquee, raison = True, _phrase_lacunes(manques)

        elif (
            not document.est_juridique
            and transition.code == "soumettre"
            and not _informations_complementaires_enregistrees(document)
        ):
            bloquee = True
            raison = (
                "Enregistrez d'abord les informations compl\u00e9mentaires du document "
                "avant de le transmettre au Responsable juridique."
            )

        elif document.est_juridique and transition.code == "valider":
            manques = lacunes_fiche(texte, avec_statut=True)
            if manques:
                bloquee, raison = True, _phrase_lacunes(manques)
        elif document.est_juridique and transition.code == "publier" and (
            texte is None or texte.statut is None or not texte.statut.autorise_publication
        ):
            bloquee, raison = True, "Le statut juridique actuel n'autorise pas la publication."
        liste.append(
            {
                "code": transition.code,
                "libelle": transition.libelle,
                "ton": transition.ton,
                "motif_obligatoire": transition.motif_obligatoire,
                "confirmer": transition.confirmer,
                "invite": transition.invite,
                "bloquee": bloquee,
                "raison": raison,
            }
        )
    return liste

def detail(document, utilisateur):
    instance = WorkflowInstance.objects.filter(document=document).first()
    etat = _etat_effectif(document, instance)
    texte = TexteJuridique.objects.select_related("statut").filter(document=document).first()
    en_attente = _validation_en_attente(document, texte)
    if document.est_juridique:
        manques = lacunes_fiche(texte, avec_statut=True)
    else:
        manques = (
            []
            if _informations_complementaires_enregistrees(document)
            else ["informations compl\u00e9mentaires du document a enregistrer"]
        )
    transitions = (
        instance.transitions.select_related("acteur").order_by("created_at", "id") if instance else []
    )
    publication = Publication.objects.filter(document=document).order_by("-date_publication", "-id").first()
    etapes = ETAPES if document.est_juridique else ETAPES_STANDARD
    positions = POSITIONS if document.est_juridique else POSITIONS_STANDARD

    def libelle(valeur):
        return Etat(valeur).label if valeur else ""

    return {
        "est_juridique": document.est_juridique,
        "etat": etat,
        "etat_libelle": libelle(etat),
        "position": positions[etat],
        "alerte": etat in ALERTES,
        "etapes": [{"code": str(code.value), "libelle": nom} for code, nom in etapes],
        "actions": _actions(document, utilisateur, etat, texte, en_attente),
        "fiche_complete": not manques,
        "lacunes": manques,
        "validation_en_attente": en_attente,
        "historique": [
            {
                "de": libelle(t.etat_depart),
                "vers": libelle(t.etat_arrivee),
                "acteur": t.acteur.get_full_name() or t.acteur.get_username(),
                "commentaire": t.commentaire,
                "date": t.created_at,
            }
            for t in transitions
        ],
        "publication": (
            {
                "etat": publication.etat,
                "date_publication": publication.date_publication,
                "date_retrait": publication.date_retrait,
                "motif_retrait": publication.motif_retrait,
            }
            if publication
            else None
        ),
    }

# --------------------------------------------------------------------------- #
# File « à traiter »
# --------------------------------------------------------------------------- #
def _element(document, date):
    texte = getattr(document, "texte_juridique", None)
    return {
        "public_id": str(document.public_id),
        "titre": document.titre,
        "numero": texte.numero if texte else "",
        "statut": texte.statut.libelle if texte and texte.statut else None,
        "date": date,
    }


def file_a_traiter(utilisateur):
    mes_roles = roles.roles_de(utilisateur)
    responsable = roles.RESPONSABLE_JURIDIQUE in mes_roles
    juridique = bool(mes_roles & JURIDIQUES)
    agent_apmf = roles.AGENT_APMF in mes_roles
    if not (responsable or juridique or agent_apmf):
        return []

    visibles = policy.queryset_visible(utilisateur).values("pk")

    def par_etat(etat):
        if etat == Etat.VALIDATION and not responsable:
            return []
        if etat == Etat.VERIFICATION and not juridique:
            return []
        if etat == Etat.SUSPENDU and not responsable:
            return []

        instances = (
            WorkflowInstance.objects.filter(
                etat=etat,
                document__etat_cycle=Document.EtatCycle.ACTIF,
                document_id__in=visibles,
            )
            .select_related("document", "document__texte_juridique", "document__texte_juridique__statut")
            .order_by("-updated_at")[:LIMITE_FILE * 3]
        )
        elements = []
        for instance in instances:
            document = instance.document
            if etat == Etat.VALIDATION:
                autorise = policy.peut(utilisateur, Action.VALIDER, document)
            elif etat == Etat.SUSPENDU:
                autorise = policy.peut(utilisateur, Action.RETIRER_PUBLICATION, document)
            elif etat == Etat.VERIFICATION:
                autorise = document.est_juridique and juridique
            else:
                type_autorise = (
                    (document.est_juridique and juridique)
                    or (not document.est_juridique and (agent_apmf or responsable))
                )
                autorise = type_autorise and policy.peut(utilisateur, Action.MODIFIER, document)
            if autorise:
                elements.append(_element(document, instance.updated_at))
                if len(elements) >= LIMITE_FILE:
                    break
        return elements

    brouillons_qs = (
        Document.objects.filter(
            etat_cycle=Document.EtatCycle.ACTIF,
            publications__isnull=True,
        )
        .filter(Q(workflow__isnull=True) | Q(workflow__etat=Etat.BROUILLON))
        .filter(pk__in=visibles)
        .select_related("texte_juridique", "texte_juridique__statut")
        .order_by("-updated_at")[:LIMITE_FILE * 3]
    )
    brouillons = []
    for document in brouillons_qs:
        type_autorise = (
            (document.est_juridique and juridique)
            or (not document.est_juridique and (agent_apmf or responsable))
        )
        if type_autorise and policy.peut(utilisateur, Action.MODIFIER, document):
            brouillons.append(_element(document, document.updated_at))
            if len(brouillons) >= LIMITE_FILE:
                break

    groupes = []
    if responsable:
        groupes.append({
            "code": "validation", "titre": "En attente de validation",
            "pour_moi": True, "elements": par_etat(Etat.VALIDATION),
        })
    if juridique:
        groupes.append({
            "code": "verification", "titre": "En vérification juridique",
            "pour_moi": True, "elements": par_etat(Etat.VERIFICATION),
        })
    corrections = par_etat(Etat.RETOUR_CORRECTION)
    preparation = par_etat(Etat.PREPARATION)
    if juridique or corrections:
        groupes.append({
            "code": "corrections", "titre": "Retournés pour correction",
            "pour_moi": True, "elements": corrections,
        })
    if juridique or preparation:
        groupes.append({
            "code": "preparation", "titre": "En préparation",
            "pour_moi": True, "elements": preparation,
        })
    if juridique or brouillons:
        groupes.append({
            "code": "brouillons", "titre": "Brouillons",
            "pour_moi": True, "elements": brouillons,
        })
    if responsable:
        groupes.append({
            "code": "suspendus", "titre": "Publications suspendues",
            "pour_moi": True, "elements": par_etat(Etat.SUSPENDU),
        })
    return groupes
