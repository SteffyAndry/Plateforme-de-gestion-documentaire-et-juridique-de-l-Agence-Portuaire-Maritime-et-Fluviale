from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

from .verrouillage import est_verrouille


class BackendAvecExpiration(ModelBackend):
    """Refuse l'authentification d'un compte expiré ou d'un identifiant verrouillé."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(get_user_model().USERNAME_FIELD)
        if username and est_verrouille(username):
            return None
        return super().authenticate(request, username=username, password=password, **kwargs)

    def user_can_authenticate(self, user):
        return super().user_can_authenticate(user) and not user.est_expire()
