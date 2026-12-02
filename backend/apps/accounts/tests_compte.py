import json

from django.contrib.auth import authenticate, get_user_model
from django.core import mail
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts import roles, tests_policy
from apps.audit.models import AuditLog

Utilisateur = get_user_model()
COMPTE = "/api/auth/compte/"
CHANGER = "/api/auth/mot-de-passe/changer/"
MDP = "motdepasse-long-1"  # mot de passe des comptes créés par la fabrique de tests
NOUVEAU = "Az7!mQ2#pL9x"


class CompteTests(tests_policy.FabriqueTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        service = cls.creer_service("SA", "Service A")
        cls.agent = cls.creer_utilisateur("agent", roles.AGENT_APMF, service)

    def setUp(self):
        super().setUp()
        cache.clear()
        self.client = APIClient()

    def connecter(self, client=None):
        client = client or self.client
        self.assertTrue(client.login(username="agent", password=MDP))

    def test_acces_anonyme_refuse(self):
        self.assertIn(self.client.get(COMPTE).status_code, (401, 403))
        reponse = self.client.post(CHANGER, {"ancien": MDP, "nouveau": NOUVEAU}, format="json")
        self.assertIn(reponse.status_code, (401, 403))

    def test_consultation_du_compte(self):
        self.connecter()
        reponse = self.client.get(COMPTE)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["username"], "agent")
        self.assertEqual(reponse.data["roles"], [roles.AGENT_APMF])
        self.assertEqual(reponse.data["service"], "Service A")
        self.assertNotIn("password", json.dumps(reponse.data, default=str).lower())
        self.assertIn("no-store", reponse["Cache-Control"])

    def test_changement_reussi_avec_trace_et_alerte(self):
        self.connecter()
        with self.captureOnCommitCallbacks(execute=True):
            reponse = self.client.post(CHANGER, {"ancien": MDP, "nouveau": NOUVEAU}, format="json")
        self.assertEqual(reponse.status_code, 200)
        self.agent.refresh_from_db()
        self.assertIsNotNone(self.agent.mdp_change_le)
        self.assertIsNone(authenticate(username="agent", password=MDP))
        self.assertIsNotNone(authenticate(username="agent", password=NOUVEAU))
        self.assertEqual(self.client.get(COMPTE).status_code, 200)  # la session courante est conservée

        self.assertTrue(
            AuditLog.objects.filter(
                nouvelle_valeur__mot_de_passe_change=True, username_snapshot="agent"
            ).exists()
        )
        for evenement in AuditLog.objects.all():
            contenu = json.dumps([evenement.ancienne_valeur, evenement.nouvelle_valeur])
            self.assertNotIn(NOUVEAU, contenu)
            self.assertNotIn(MDP, contenu)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["agent@apmf.local"])
        self.assertIn("modifié", mail.outbox[0].subject)

    def test_changements_refuses(self):
        self.connecter()
        cas = {
            "ancien incorrect": ({"ancien": "faux-mot-de-passe-12", "nouveau": NOUVEAU}, "ancien"),
            "trop court": ({"ancien": MDP, "nouveau": "Ab1"}, "nouveau"),
            "uniquement des chiffres": ({"ancien": MDP, "nouveau": "123456789012"}, "nouveau"),
            "identique à l'actuel": ({"ancien": MDP, "nouveau": MDP}, "nouveau"),
        }
        for nom, (charge, champ) in cas.items():
            with self.subTest(cas=nom):
                reponse = self.client.post(CHANGER, charge, format="json")
                self.assertEqual(reponse.status_code, 400)
                self.assertIn(champ, reponse.data)
        self.assertIsNotNone(authenticate(username="agent", password=MDP))  # rien n'a changé
        self.assertTrue(
            AuditLog.objects.filter(
                nouvelle_valeur__changement_mot_de_passe="ancien mot de passe incorrect",
                resultat=AuditLog.Resultat.ECHEC,
            ).exists()
        )

    def test_les_autres_sessions_sont_fermees(self):
        autre_session = APIClient()
        self.connecter(autre_session)
        self.assertEqual(autre_session.get(COMPTE).status_code, 200)

        self.connecter()
        reponse = self.client.post(CHANGER, {"ancien": MDP, "nouveau": NOUVEAU}, format="json")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(self.client.get(COMPTE).status_code, 200)
        self.assertIn(autre_session.get(COMPTE).status_code, (401, 403))
