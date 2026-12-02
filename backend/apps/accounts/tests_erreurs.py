"""Gestion sécurisée des erreurs et journalisation applicative (CDC §23, §28, §41)."""

import json
import logging
from logging.handlers import RotatingFileHandler

from django.test import Client, TestCase, override_settings
from django.urls import path
from rest_framework.permissions import AllowAny
from rest_framework.test import APIClient
from rest_framework.views import APIView


class VueEnPanne(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        raise RuntimeError("detail-secret-interne")


def vue_django_en_panne(request):
    raise RuntimeError("detail-secret-django")


# Configuration d'URL réservée aux tests : deux vues qui échouent volontairement.
urlpatterns = [
    path("api/panne/", VueEnPanne.as_view()),
    path("api/panne-django/", vue_django_en_panne),
]
handler404 = "config.erreurs.introuvable"
handler500 = "config.erreurs.erreur_500"


@override_settings(ROOT_URLCONF="apps.accounts.tests_erreurs")
class ErreursTests(TestCase):
    def test_exception_imprevue_renvoie_une_reference_sans_detail(self):
        with self.assertLogs("jdoc.erreurs", level="ERROR") as journal:
            reponse = APIClient().get("/api/panne/")
        self.assertEqual(reponse.status_code, 500)
        corps = reponse.json()
        self.assertEqual(corps["detail"], "Une erreur interne est survenue.")
        self.assertRegex(corps["reference"], r"^[0-9A-F]{10}$")
        texte = reponse.content.decode()
        self.assertNotIn("detail-secret-interne", texte)
        self.assertNotIn("Traceback", texte)
        trace = "\n".join(journal.output)
        self.assertIn(corps["reference"], trace)
        self.assertIn("detail-secret-interne", trace)
        self.assertIn("Content-Security-Policy", reponse)

    def test_erreur_hors_drf_renvoie_du_json_pour_l_api(self):
        client = Client(raise_request_exception=False)
        with self.assertLogs("django.request", level="ERROR"):
            with self.assertLogs("jdoc.erreurs", level="ERROR") as journal:
                reponse = client.get("/api/panne-django/")
        self.assertEqual(reponse.status_code, 500)
        corps = reponse.json()
        self.assertEqual(corps["detail"], "Une erreur interne est survenue.")
        self.assertIn(corps["reference"], "\n".join(journal.output))
        self.assertNotIn("detail-secret-django", reponse.content.decode())

    def test_introuvable_en_json_pour_l_api(self):
        reponse = Client(raise_request_exception=False).get("/api/inexistant/")
        self.assertEqual(reponse.status_code, 404)
        self.assertEqual(reponse.json(), {"detail": "Ressource introuvable."})

    def test_introuvable_hors_api_en_texte_brut(self):
        reponse = Client(raise_request_exception=False).get("/inexistant/")
        self.assertEqual(reponse.status_code, 404)
        self.assertTrue(reponse["Content-Type"].startswith("text/plain"))


class ErreursHabituellesTests(TestCase):
    def test_erreurs_drf_habituelles_inchangees(self):
        reponse = APIClient().get("/api/auth/moi/")
        self.assertIn(reponse.status_code, (401, 403))
        self.assertIn("detail", reponse.json())

    def test_echec_csrf_en_json(self):
        client = Client(enforce_csrf_checks=True)
        with self.assertLogs("django.security.csrf", level="WARNING"):
            reponse = client.post(
                "/api/auth/login/",
                data=json.dumps({"username": "x", "password": "y"}),
                content_type="application/json",
            )
        self.assertEqual(reponse.status_code, 403)
        self.assertEqual(
            reponse.json(),
            {"detail": "La vérification de sécurité a échoué. Rechargez la page puis réessayez."},
        )

    def test_journal_applicatif_ecrit_dans_un_fichier_avec_rotation(self):
        gestionnaires = logging.getLogger("jdoc").handlers
        self.assertTrue(any(isinstance(h, RotatingFileHandler) for h in gestionnaires))