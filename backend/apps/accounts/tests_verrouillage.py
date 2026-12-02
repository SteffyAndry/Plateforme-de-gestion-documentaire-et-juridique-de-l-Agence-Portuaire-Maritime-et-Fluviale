from datetime import timedelta

from django.contrib.auth import authenticate
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Utilisateur
from apps.accounts.verrouillage import est_verrouille
from apps.audit.models import AuditLog

MDP = "motdepasse-long-1"


class VerrouillageTests(TestCase):
    def setUp(self):
        Utilisateur.objects.create_user("alice", "alice@apmf.local", MDP)
        Utilisateur.objects.create_user("bob", "bob@apmf.local", MDP)

    def echecs(self, username, nombre):
        for _ in range(nombre):
            self.assertIsNone(authenticate(username=username, password="mauvais"))

    def test_verrouille_apres_cinq_echecs(self):
        self.echecs("alice", 4)
        self.assertFalse(est_verrouille("alice"))
        self.echecs("alice", 1)
        self.assertTrue(est_verrouille("alice"))

    def test_bon_mot_de_passe_refuse_pendant_le_verrouillage(self):
        self.echecs("alice", 5)
        self.assertIsNone(authenticate(username="alice", password=MDP))

    def test_autre_utilisateur_non_affecte(self):
        self.echecs("alice", 5)
        self.assertIsNotNone(authenticate(username="bob", password=MDP))

    def test_connexion_reussie_remet_le_compteur_a_zero(self):
        self.echecs("alice", 3)
        self.assertTrue(self.client.login(username="alice", password=MDP))
        self.echecs("alice", 4)
        self.assertFalse(est_verrouille("alice"))

    def test_echecs_anciens_ignores(self):
        ancien = timezone.now() - timedelta(minutes=20)
        for _ in range(5):
            AuditLog.objects.create(
                action=AuditLog.Action.ECHEC_CONNEXION,
                username_snapshot="alice",
                resultat=AuditLog.Resultat.ECHEC,
                horodatage=ancien,
            )
        self.assertFalse(est_verrouille("alice"))
        self.echecs("alice", 4)
        self.assertFalse(est_verrouille("alice"))
