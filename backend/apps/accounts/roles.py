from django.contrib.auth.models import Group

ADMIN_SYSTEME = "ROLE_ADMIN_SYSTEME"
ADMIN_APPLICATIF = "ROLE_ADMIN_APPLICATIF"
AGENT_JURIDIQUE = "ROLE_AGENT_JURIDIQUE"
RESPONSABLE_JURIDIQUE = "ROLE_RESPONSABLE_JURIDIQUE"
AGENT_APMF = "ROLE_AGENT_APMF"

ROLES = {
    ADMIN_SYSTEME: "Administrateur système",
    ADMIN_APPLICATIF: "Administrateur applicatif",
    AGENT_JURIDIQUE: "Agent juridique",
    RESPONSABLE_JURIDIQUE: "Responsable du Service juridique",
    AGENT_APMF: "Agent APMF",
}


def _utilisateur_actif(utilisateur):
    """Un compte anonyme, désactivé ou expiré n'a aucun rôle."""
    if utilisateur is None or not getattr(utilisateur, "is_authenticated", False):
        return False
    if not utilisateur.is_active:
        return False
    est_expire = getattr(utilisateur, "est_expire", None)
    return not (est_expire and est_expire())


def roles_de(utilisateur):
    """Ensemble des rôles (codes ROLE_*) de l'utilisateur."""
    if not _utilisateur_actif(utilisateur):
        return set()
    return set(utilisateur.groups.filter(name__in=ROLES).values_list("name", flat=True))


def utilisateur_a_role(utilisateur, role):
    return role in roles_de(utilisateur)


def attribuer_role(utilisateur, role):
    if role not in ROLES:
        raise ValueError(f"Rôle inconnu : {role}")
    utilisateur.groups.add(Group.objects.get(name=role))


def retirer_role(utilisateur, role):
    if role not in ROLES:
        raise ValueError(f"Rôle inconnu : {role}")
    utilisateur.groups.remove(Group.objects.get(name=role))
