import uuid

from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts import roles
from apps.audit.models import AuditLog

from . import tests_policy

MDP = "motdepasse-long-1"
CONNEXION = "/api/auth/login/"


class AuthApiTests(tests_policy.FabriqueTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        service = cls.creer_service("SA", "Service A")
        cls.agent = cls.creer_utilisateur("agent", roles.AGENT_APMF, service)

    def setUp(self):
        cache.clear()  # remet à zéro la limitation de débit entre les tests
        self.client = APIClient()

    def connexion(self, client=None, mot_de_passe=MDP, **entetes):
        return (client or self.client).post(
            CONNEXION,
            {"username": "agent", "password": mot_de_passe},
            format="json",
            **entetes,
        )

    def test_csrf_pose_le_cookie(self):
        reponse = self.client.get("/api/auth/csrf/")
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("csrftoken", reponse.cookies)

    def test_connexion_sans_csrf_refusee(self):
        client = APIClient(enforce_csrf_checks=True)
        self.assertEqual(self.connexion(client).status_code, 403)

    def test_connexion_avec_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        client.get("/api/auth/csrf/")
        jeton = client.cookies["csrftoken"].value
        reponse = self.connexion(client, HTTP_X_CSRFTOKEN=jeton)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["username"], "agent")
        self.assertEqual(client.get("/api/auth/moi/").status_code, 200)
        self.assertTrue(
            AuditLog.objects.filter(
                action=AuditLog.Action.CONNEXION, username_snapshot="agent"
            ).exists()
        )

    def test_mauvais_mot_de_passe(self):
        reponse = self.connexion(mot_de_passe="mauvais")
        self.assertEqual(reponse.status_code, 401)
        self.assertEqual(reponse.data["detail"], "Identifiants invalides.")
        self.assertTrue(
            AuditLog.objects.filter(
                action=AuditLog.Action.ECHEC_CONNEXION, username_snapshot="agent"
            ).exists()
        )

    def test_verrouillage_apres_cinq_echecs(self):
        for _ in range(5):
            self.assertEqual(self.connexion(mot_de_passe="mauvais").status_code, 401)
        self.assertEqual(self.connexion().status_code, 429)

    def test_moi_exige_une_connexion(self):
        self.assertEqual(self.client.get("/api/auth/moi/").status_code, 403)

    def test_moi_renvoie_les_roles(self):
        self.client.force_authenticate(self.agent)
        reponse = self.client.get("/api/auth/moi/")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["roles"], [roles.AGENT_APMF])

    def test_deconnexion(self):
        self.assertEqual(self.connexion().status_code, 200)
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        self.assertEqual(self.client.get("/api/auth/moi/").status_code, 403)
        self.assertTrue(
            AuditLog.objects.filter(
                action=AuditLog.Action.DECONNEXION, username_snapshot="agent"
            ).exists()
        )

    def test_compte_expire_refuse(self):
        from datetime import timedelta

        from django.utils import timezone

        self.creer_utilisateur(
            "perime", roles.AGENT_APMF, date_expiration=timezone.now() - timedelta(days=1)
        )
        reponse = self.client.post(
            CONNEXION, {"username": "perime", "password": MDP}, format="json"
        )
        self.assertEqual(reponse.status_code, 401)


class DocumentApiTests(tests_policy.FabriqueTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        sa = cls.creer_service("SA", "Service A")
        sb = cls.creer_service("SB", "Service B")
        cls.agent_b = cls.creer_utilisateur("agent_b", roles.AGENT_APMF, sb)
        cls.admin = cls.creer_utilisateur("admin_sys", roles.ADMIN_SYSTEME)
        proprietaire = cls.creer_utilisateur("proprio", roles.AGENT_APMF, sa)
        cls.interne = cls.creer_document("interne", 2, sa, proprietaire)
        cls.restreint = cls.creer_document("restreint", 4, sa, proprietaire)

    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def url(self, document):
        return f"/api/documents/{document.public_id}/"

    def evenements(self, document, action):
        return AuditLog.objects.filter(
            objet_type="ged.document", objet_id=str(document.public_id), action=action
        )

    def test_liste_anonyme_refusee(self):
        self.assertEqual(self.client.get("/api/documents/").status_code, 403)

    def test_liste_filtree_par_les_droits(self):
        self.client.force_authenticate(self.agent_b)
        reponse = self.client.get("/api/documents/")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(
            {d["titre"] for d in reponse.data["results"]}, {"interne"}
        )
        self.assertEqual(reponse.data["count"], 1)

    def test_liste_vide_pour_l_administrateur_systeme(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get("/api/documents/").data["count"], 0)

    def test_detail_autorise_et_journalise(self):
        self.client.force_authenticate(self.agent_b)
        reponse = self.client.get(self.url(self.interne))
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["titre"], "interne")
        self.assertEqual(
            self.evenements(self.interne, AuditLog.Action.CONSULTATION).count(), 1
        )

    def test_detail_refuse_403_et_journalise(self):
        self.client.force_authenticate(self.agent_b)
        reponse = self.client.get(self.url(self.restreint))
        self.assertEqual(reponse.status_code, 403)
        evenement = self.evenements(self.restreint, AuditLog.Action.REFUS_ACCES).get()
        self.assertEqual(evenement.username_snapshot, "agent_b")
        self.assertEqual(evenement.nouvelle_valeur, {"action_demandee": "CONSULTER"})

    def test_detail_inconnu_404(self):
        self.client.force_authenticate(self.agent_b)
        self.assertEqual(self.client.get(f"/api/documents/{uuid.uuid4()}/").status_code, 404)

    def test_detail_anonyme_refuse(self):
        self.assertEqual(self.client.get(self.url(self.interne)).status_code, 403)
