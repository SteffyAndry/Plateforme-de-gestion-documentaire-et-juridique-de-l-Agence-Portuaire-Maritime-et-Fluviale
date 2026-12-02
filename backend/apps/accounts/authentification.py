"""Authentification par session qui exige le second facteur des comptes administrateurs (CDC §22).

Une session d'administrateur ouverte sans passer par le second facteur (marqueur « mfa_ok »
absent) n'authentifie personne : toute l'API la refuse.
"""

from rest_framework.authentication import SessionAuthentication

from . import double_mdp, mfa


class SessionAvecSecondFacteur(SessionAuthentication):
    def authenticate(self, request):
        resultat = super().authenticate(request)
        if resultat is None:
            return None
        utilisateur = resultat[0]

        if (
            double_mdp.est_exige(utilisateur)
            and not request.session.get("double_mdp_ok")
        ):
            return None

        if mfa.est_exige(utilisateur) and not request.session.get("mfa_ok"):
            return None

        return resultat