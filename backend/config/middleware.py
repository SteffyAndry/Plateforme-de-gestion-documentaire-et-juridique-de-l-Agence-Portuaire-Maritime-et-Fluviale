"""En-têtes de sécurité et fermeture de la console d'administration Django.

Cahier des charges §22 (administrateurs), §23 et §41 (sécurité applicative).

- Les en-têtes ne sont ajoutés que s'ils sont absents : une vue qui définit déjà son
  Cache-Control (téléchargements, données personnelles) garde sa valeur.
- Les réponses JSON de l'API reçoivent une politique CSP stricte (rien n'est chargeable).
- Les réponses de fichiers (PDF, images) reçoivent une politique plus légère, pour que le
  navigateur puisse les afficher.
- La console /admin/ de Django est fermée (404) tant que ADMIN_DJANGO_ACTIVE est faux.
  La politique CSP du frontend (React) est posée par Nginx en production.
"""

from django.conf import settings
from django.http import HttpResponseNotFound

CSP_API = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
CSP_FICHIER = "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
CSP_ADMIN = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)
PERMISSIONS = (
    "accelerometer=(), autoplay=(), camera=(), display-capture=(), geolocation=(), "
    "gyroscope=(), magnetometer=(), microphone=(), payment=(), usb=()"
)


class EntetesSecurite:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        chemin = request.path
        if chemin.startswith("/admin/") and not getattr(settings, "ADMIN_DJANGO_ACTIVE", False):
            reponse = HttpResponseNotFound()
        else:
            reponse = self.get_response(request)
        self._appliquer(chemin, reponse)
        return reponse

    @staticmethod
    def _appliquer(chemin, reponse):
        entetes = reponse.headers
        admin = chemin.startswith("/admin/")
        if admin:
            csp = CSP_ADMIN
        elif entetes.get("Content-Type", "").startswith("application/json"):
            csp = CSP_API
        else:
            csp = CSP_FICHIER
        entetes.setdefault("Content-Security-Policy", csp)
        entetes.setdefault("Permissions-Policy", PERMISSIONS)
        entetes.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        entetes.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        if admin or chemin.startswith("/api/"):
            entetes.setdefault("Cache-Control", "no-store")