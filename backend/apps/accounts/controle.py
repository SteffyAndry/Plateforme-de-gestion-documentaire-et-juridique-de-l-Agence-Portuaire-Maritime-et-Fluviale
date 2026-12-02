"""Contrôle d'accès avec journalisation (cahier des charges §20, §40).

À utiliser dans toutes les vues et services qui donnent accès à un document, à la place d'un
appel direct à policy.peut() :

    exiger_acces(request.user, Action.TELECHARGER, document, request=request)

- refus  : événement REFUS_ACCES (résultat REFUS) puis PermissionDenied (HTTP 403) ;
- succès : événement CONSULTATION ou TELECHARGEMENT. Les autres actions sont journalisées
  par le service métier qui les exécute.
"""

from django.core.exceptions import PermissionDenied

from apps.audit.models import AuditLog
from apps.audit.services import journaliser

from .policy import Action, peut

_AUDIT_SUCCES = {
    Action.CONSULTER: AuditLog.Action.CONSULTATION,
    Action.TELECHARGER: AuditLog.Action.TELECHARGEMENT,
}


def _acteur(utilisateur):
    """Un compte anonyme n'est pas rattachable au journal : on enregistre None."""
    return utilisateur if getattr(utilisateur, "is_authenticated", False) else None


def verifier_acces(utilisateur, action, document, request=None):
    """Renvoie True ou False et journalise la décision. Ne lève pas d'exception."""
    action = Action(action)  # ValueError si l'action est inconnue
    acteur = _acteur(utilisateur)

    if peut(utilisateur, action, document):
        evenement = _AUDIT_SUCCES.get(action)
        if evenement is not None:
            journaliser(
                evenement,
                utilisateur=acteur,
                objet=document,
                request=request,
                resultat=AuditLog.Resultat.SUCCES,
            )
        return True

    journaliser(
        AuditLog.Action.REFUS_ACCES,
        utilisateur=acteur,
        objet=document,
        request=request,
        resultat=AuditLog.Resultat.REFUS,
        nouvelle_valeur={"action_demandee": action.value},
    )
    return False


def exiger_acces(utilisateur, action, document, request=None):
    """Comme verifier_acces(), mais lève PermissionDenied en cas de refus."""
    if not verifier_acces(utilisateur, action, document, request=request):
        raise PermissionDenied("Accès refusé.")
    return True
