"""Protection des statuts utilisés par le programme et séparation des droits (CDC §7, §31)."""

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts import roles
from apps.accounts.models import Utilisateur
from apps.audit.models import AuditLog
from apps.referentiels.models import StatutJuridique


def _compte(username, role):
    utilisateur = Utilisateur.objects.create_user(
        username=username,
        email=f"{username}@example.test",
        password="Mot-de-passe-de-test-123",
    )
    roles.attribuer_role(utilisateur, role)
    return utilisateur


def _client(utilisateur):
    client = APIClient()
    client.force_login(utilisateur)
    return client


def _url(statut, action):
    return f"/api/referentiels/statuts/{statut.pk}/{action}/"


class ProtectionStatutsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.responsable = _compte("resp_protection", roles.RESPONSABLE_JURIDIQUE)
        cls.admin = _compte("admin_protection", roles.ADMIN_APPLICATIF)

    def _statut(self, code):
        statut, _ = StatutJuridique.objects.get_or_create(
            code=code, defaults={"libelle": code, "autorise_publication": True}
        )
        statut.actif = True
        statut.save(update_fields=["actif"])
        return statut

    def test_statuts_utilises_par_le_programme_non_desactivables(self):
        client = _client(self.responsable)
        for code in ("non_verifie", "a_verifier", "en_vigueur", "abroge"):
            with self.subTest(code=code):
                statut = self._statut(code)
                reponse = client.post(_url(statut, "desactiver"), {}, format="json")
                self.assertEqual(reponse.status_code, 400)
                statut.refresh_from_db()
                self.assertTrue(statut.actif)

    def test_statut_ordinaire_desactivable_et_trace(self):
        statut = self._statut("statut_ordinaire_test")
        avant = AuditLog.objects.count()
        reponse = _client(self.responsable).post(_url(statut, "desactiver"), {}, format="json")
        self.assertEqual(reponse.status_code, 200)
        statut.refresh_from_db()
        self.assertFalse(statut.actif)
        self.assertGreater(AuditLog.objects.count(), avant)

    def test_administrateur_applicatif_ne_decide_pas_du_statut_publiable(self):
        statut = self._statut("statut_droits_test")
        reponse = _client(self.admin).patch(
            f"/api/referentiels/statuts/{statut.pk}/",
            {"autorise_publication": False},
            format="json",
        )
        self.assertEqual(reponse.status_code, 403)
        statut.refresh_from_db()
        self.assertTrue(statut.autorise_publication)
        self.assertTrue(
            AuditLog.objects.filter(action=AuditLog.Action.REFUS_ACCES, username_snapshot="admin_protection").exists()
        )

    def test_responsable_modifie_le_reglage_publiable(self):
        statut = self._statut("statut_modif_test")
        reponse = _client(self.responsable).patch(
            f"/api/referentiels/statuts/{statut.pk}/",
            {"autorise_publication": False},
            format="json",
        )
        self.assertEqual(reponse.status_code, 200)
        statut.refresh_from_db()
        self.assertFalse(statut.autorise_publication)