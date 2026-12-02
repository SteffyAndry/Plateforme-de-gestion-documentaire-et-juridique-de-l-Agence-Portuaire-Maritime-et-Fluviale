"""Réglages réservés aux tests de charge (CDC §34, §35).

À n'utiliser qu'avec une base dont le nom commence par « jdoc_charge » : la limitation de débit
est levée pour qu'une seule machine puisse mesurer l'application. Le module refuse de se charger
sur toute autre base (garde-fou contre un usage accidentel en production).
"""

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F401,F403

if not str(DATABASES["default"]["NAME"]).startswith("jdoc_charge"):  # noqa: F405
    raise ImproperlyConfigured("config.settings_charge est réservé à une base « jdoc_charge ».")

DEBUG = False
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
MFA_ADMIN_OBLIGATOIRE = False
REST_FRAMEWORK = {  # noqa: F405
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_RATES": {"anon": "1000000/min", "user": "1000000/min", "login": "1000000/min"},
}