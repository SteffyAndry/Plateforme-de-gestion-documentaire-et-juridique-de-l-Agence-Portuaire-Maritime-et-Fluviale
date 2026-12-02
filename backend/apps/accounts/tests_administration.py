import json
from datetime import date, timedelta

from django.contrib.auth import authenticate, get_user_model
from django.core import mail
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts import administration, roles, tests_policy
from apps.accounts.verrouillage import est_verrouille
from apps.audit.models import AuditLog
from apps.audit.services import journaliser

Utilisateur = get_user_model()
URL = "/api/admin/utilisateurs/"
MDP = "/api/auth/mot-de-passe/"
Action = AuditLog.Action


class BaseAdministration(tests_policy.FabriqueTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.service_a = cls.creer_service("SA", "Service A")
        cls.service_b = cls.creer_service("SB", "Service B")
        cls.admin = cls.creer_utilisateur("admin_app", roles.ADMIN_APPLICATIF, cls.service_a)
        cls.admin_sys = cls.creer_utilisateur("admin_sys", roles.ADMIN_SYSTEME)
        cls.agent = cls.creer_utilisateur("agent", roles.AGENT_APMF, cls.service_a)
        cls.responsable = cls.creer_utilisateur("responsable", roles.RESPONSABLE_JURIDIQUE, cls.service_a)

    def setUp(self):
        super().setUp()
        cache.clear()
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def charge(self, **extra):
        base = {
            "username": "nouvel_agent",
            "email": "nouvel.agent@apmf.local",
            "first_name": "Nora",
            "last_name": "Rakoto",
            "matricule": "M-001",
            "service": "SA",
            "roles": [roles.AGENT_APMF],
        }
        base.update(extra)
        return base

    def creer_compte(self):
        utilisateur, lien = administration.creer(
            self.admin,
            {
                "username": "nouveau",
                "email": "nouveau@apmf.local",
                "first_name": "Nora",
                "last_name": "R",
                "matricule": "",
                "service": self.service_a,
                "date_expiration": None,
            },
            [roles.AGENT_APMF],
        )
        uid, token = lien.rstrip("/").split("/")[-2:]
        return utilisateur, uid, token

    def evenements(self, action, utilisateur):
        return AuditLog.objects.filter(
            action=action, objet_type="accounts.utilisateur", objet_id=str(utilisateur.pk)
        )


class AccesEtListeTests(BaseAdministration):
    def test_acces_refuse(self):
        self.client.force_authenticate(None)
        for chemin in ("", "options/", f"{self.agent.pk}/"):
            self.assertIn(self.client.get(URL + chemin).status_code, (401, 403))
        self.assertIn(self.client.post(URL, self.charge(), format="json").status_code, (401, 403))
        for utilisateur in (self.agent, self.responsable, self.admin_sys):
            self.client.force_authenticate(utilisateur)
            self.assertEqual(self.client.get(URL).status_code, 403)
            self.assertEqual(self.client.post(URL, self.charge(), format="json").status_code, 403)
        self.assertTrue(
            AuditLog.objects.filter(
                action=Action.REFUS_ACCES, objet_type="accounts.utilisateur", username_snapshot="agent"
            ).exists()
        )
        self.assertFalse(Utilisateur.objects.filter(username="nouvel_agent").exists())

    def test_liste_et_filtres(self):
        reponse = self.client.get(URL)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["count"], Utilisateur.objects.count())

        def identifiants(params):
            return [u["username"] for u in self.client.get(URL, params).data["results"]]

        self.assertEqual(identifiants({"role": roles.AGENT_APMF}), ["agent"])
        self.assertEqual(identifiants({"actif": "false"}), [])
        self.assertEqual(identifiants({"q": "respons"}), ["responsable"])
        self.assertEqual(sorted(identifiants({"service": "SA"})), ["admin_app", "agent", "responsable"])
        self.assertEqual(self.client.get(URL, {"role": "ROLE_INCONNU"}).status_code, 400)

    def test_options(self):
        donnees = self.client.get(URL + "options/").data
        codes = [r["code"] for r in donnees["roles"]]
        self.assertIn(roles.AGENT_APMF, codes)
        self.assertNotIn(roles.ADMIN_SYSTEME, codes)
        self.assertIn("SA", [s["code"] for s in donnees["services"]])

    def test_representation_sans_secret(self):
        donnees = self.client.get(f"{URL}{self.agent.pk}/").data
        self.assertEqual(donnees["roles"], [roles.AGENT_APMF])
        self.assertTrue(donnees["mdp_defini"])
        self.assertFalse(donnees["verrouille"])
        self.assertTrue(donnees["gerable"])
        self.assertFalse(donnees["est_moi"])
        self.assertNotIn("password", json.dumps(donnees, default=str).lower())
        self.assertFalse(self.client.get(f"{URL}{self.admin_sys.pk}/").data["gerable"])
        self.assertTrue(self.client.get(f"{URL}{self.admin.pk}/").data["est_moi"])


class CreationTests(BaseAdministration):
    def test_creation_sans_mot_de_passe_et_envoi_du_lien(self):
        with self.captureOnCommitCallbacks(execute=True):
            reponse = self.client.post(URL, self.charge(), format="json")
        self.assertEqual(reponse.status_code, 201)
        utilisateur = Utilisateur.objects.get(username="nouvel_agent")
        self.assertFalse(utilisateur.has_usable_password())
        self.assertEqual(roles.roles_de(utilisateur), {roles.AGENT_APMF})
        self.assertEqual(utilisateur.service, self.service_a)
        self.assertIsNone(reponse.data["lien_definition"])  # visible seulement en développement
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["nouvel.agent@apmf.local"])
        self.assertIn("/mot-de-passe/", mail.outbox[0].body)
        evenement = self.evenements(Action.CREATION, utilisateur).get()
        self.assertEqual(evenement.nouvelle_valeur["roles"], [roles.AGENT_APMF])
        self.assertNotIn("password", json.dumps(evenement.nouvelle_valeur).lower())

    def test_creations_refusees(self):
        cas = {
            "identifiant existant": {"username": "AGENT"},
            "e-mail existant": {"email": "agent@apmf.local"},
            "identifiant invalide": {"username": "avec espace"},
            "e-mail invalide": {"email": "pas-un-email"},
            "rôle administrateur système": {"roles": [roles.ADMIN_SYSTEME]},
            "rôle inconnu": {"roles": ["ROLE_INCONNU"]},
            "service inconnu": {"service": "ZZ"},
            "expiration passée": {"date_expiration": "2000-01-01"},
        }
        for nom, extra in cas.items():
            with self.subTest(cas=nom):
                reponse = self.client.post(URL, self.charge(**extra), format="json")
                self.assertEqual(reponse.status_code, 400)
        self.assertFalse(Utilisateur.objects.filter(username="nouvel_agent").exists())


class MotDePasseTests(BaseAdministration):
    def test_definition_par_lien_a_usage_unique(self):
        utilisateur, uid, token = self.creer_compte()
        public = APIClient()
        verification = public.get(MDP + "verifier/", {"uid": uid, "token": token})
        self.assertEqual(verification.status_code, 200)
        self.assertEqual(verification.data["username"], "nouveau")

        faible = public.post(MDP + "definir/", {"uid": uid, "token": token, "nouveau": "Ab1"}, format="json")
        self.assertEqual(faible.status_code, 400)
        self.assertIn("nouveau", faible.data)

        solide = "Az7!mQ2#pL9x"
        reussite = public.post(MDP + "definir/", {"uid": uid, "token": token, "nouveau": solide}, format="json")
        self.assertEqual(reussite.status_code, 200)
        utilisateur.refresh_from_db()
        self.assertIsNotNone(utilisateur.mdp_change_le)
        self.assertIsNotNone(authenticate(username="nouveau", password=solide))

        second = public.post(
            MDP + "definir/", {"uid": uid, "token": token, "nouveau": "Bx8@Nw3$kR4z"}, format="json"
        )
        self.assertEqual(second.status_code, 400)  # le lien ne sert qu'une fois
        for evenement in AuditLog.objects.all():
            self.assertNotIn(solide, json.dumps([evenement.ancienne_valeur, evenement.nouvelle_valeur]))
        self.assertTrue(
            AuditLog.objects.filter(
                nouvelle_valeur__mot_de_passe_defini=True, username_snapshot="nouveau"
            ).exists()
        )

    def test_liens_invalides(self):
        public = APIClient()
        self.assertEqual(public.get(MDP + "verifier/", {"uid": "xx", "token": "yy"}).status_code, 400)
        reponse = public.post(
            MDP + "definir/", {"uid": "xx", "token": "yy", "nouveau": "Az7!mQ2#pL9x"}, format="json"
        )
        self.assertEqual(reponse.status_code, 400)

        utilisateur, uid, token = self.creer_compte()
        Utilisateur.objects.filter(pk=utilisateur.pk).update(is_active=False)
        self.assertEqual(public.get(MDP + "verifier/", {"uid": uid, "token": token}).status_code, 400)

    def test_envoi_d_un_lien_de_reinitialisation(self):
        with self.captureOnCommitCallbacks(execute=True):
            reponse = self.client.post(f"{URL}{self.agent.pk}/lien/", {}, format="json")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Réinitialisation", mail.outbox[0].subject)
        Utilisateur.objects.filter(pk=self.agent.pk).update(is_active=False)
        self.assertEqual(self.client.post(f"{URL}{self.agent.pk}/lien/", {}, format="json").status_code, 400)


class ModificationTests(BaseAdministration):
    def test_modification_journalisee_avec_ancienne_et_nouvelle_valeur(self):
        reponse = self.client.patch(
            f"{URL}{self.agent.pk}/",
            {"email": "agent.nouveau@apmf.local", "service": "SB", "matricule": "M-9"},
            format="json",
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["email"], "agent.nouveau@apmf.local")
        self.assertEqual(reponse.data["service"]["code"], "SB")
        evenement = self.evenements(Action.MODIFICATION, self.agent).latest("rang")
        self.assertEqual(evenement.ancienne_valeur["email"], "agent@apmf.local")
        self.assertEqual(evenement.nouvelle_valeur["email"], "agent.nouveau@apmf.local")

    def test_modifications_refusees(self):
        url = f"{URL}{self.agent.pk}/"
        self.assertEqual(self.client.patch(url, {"username": "autre"}, format="json").status_code, 400)
        self.assertEqual(
            self.client.patch(url, {"email": "responsable@apmf.local"}, format="json").status_code, 400
        )
        propre = f"{URL}{self.admin.pk}/"
        self.assertEqual(self.client.patch(propre, {"service": "SB"}, format="json").status_code, 400)
        self.assertEqual(
            self.client.patch(f"{URL}{self.admin_sys.pk}/", {"matricule": "X"}, format="json").status_code, 400
        )

    def test_expiration_immediate_d_un_compte(self):
        hier = (date.today() - timedelta(days=1)).isoformat()
        reponse = self.client.patch(f"{URL}{self.agent.pk}/", {"date_expiration": hier}, format="json")
        self.assertEqual(reponse.status_code, 200)
        self.assertTrue(reponse.data["est_expire"])
        self.assertIsNone(authenticate(username="agent", password="motdepasse-long-1"))
        self.assertEqual(roles.roles_de(Utilisateur.objects.get(pk=self.agent.pk)), set())
        reponse = self.client.patch(f"{URL}{self.agent.pk}/", {"date_expiration": None}, format="json")
        self.assertFalse(reponse.data["est_expire"])
        self.assertIsNotNone(authenticate(username="agent", password="motdepasse-long-1"))


class ActivationRolesEtVerrouillageTests(BaseAdministration):
    def test_desactivation_et_reactivation(self):
        url = f"{URL}{self.agent.pk}/"
        reponse = self.client.post(url + "desactiver/", {}, format="json")
        self.assertEqual(reponse.status_code, 200)
        self.assertFalse(reponse.data["is_active"])
        self.assertIsNone(authenticate(username="agent", password="motdepasse-long-1"))
        self.assertEqual(self.client.post(url + "desactiver/", {}, format="json").status_code, 400)
        evenement = self.evenements(Action.MODIFICATION, self.agent).latest("rang")
        self.assertEqual(evenement.nouvelle_valeur, {"is_active": False})

        reponse = self.client.post(url + "reactiver/", {}, format="json")
        self.assertTrue(reponse.data["is_active"])
        self.assertIsNotNone(authenticate(username="agent", password="motdepasse-long-1"))

    def test_desactivations_refusees(self):
        self.assertEqual(
            self.client.post(f"{URL}{self.admin.pk}/desactiver/", {}, format="json").status_code, 400
        )
        self.assertEqual(
            self.client.post(f"{URL}{self.admin_sys.pk}/desactiver/", {}, format="json").status_code, 400
        )
        self.assertTrue(Utilisateur.objects.get(pk=self.admin_sys.pk).is_active)

    def test_attribution_des_roles(self):
        url = f"{URL}{self.agent.pk}/roles/"
        reponse = self.client.post(url, {"roles": [roles.AGENT_JURIDIQUE]}, format="json")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["roles"], [roles.AGENT_JURIDIQUE])
        self.assertEqual(roles.roles_de(Utilisateur.objects.get(pk=self.agent.pk)), {roles.AGENT_JURIDIQUE})
        evenement = AuditLog.objects.filter(action=Action.MODIFICATION_PERMISSIONS).latest("rang")
        self.assertEqual(evenement.ancienne_valeur, {"roles": [roles.AGENT_APMF]})
        self.assertEqual(evenement.nouvelle_valeur, {"roles": [roles.AGENT_JURIDIQUE]})
        self.assertEqual(self.client.post(url, {"roles": []}, format="json").data["roles"], [])

    def test_attributions_refusees(self):
        url = f"{URL}{self.agent.pk}/roles/"
        self.assertEqual(self.client.post(url, {"roles": [roles.ADMIN_SYSTEME]}, format="json").status_code, 400)
        self.assertEqual(self.client.post(url, {"roles": ["ROLE_INCONNU"]}, format="json").status_code, 400)
        propre = f"{URL}{self.admin.pk}/roles/"
        self.assertEqual(self.client.post(propre, {"roles": [roles.AGENT_APMF]}, format="json").status_code, 400)
        autre = f"{URL}{self.admin_sys.pk}/roles/"
        self.assertEqual(self.client.post(autre, {"roles": [roles.AGENT_APMF]}, format="json").status_code, 400)
        self.assertEqual(roles.roles_de(Utilisateur.objects.get(pk=self.admin.pk)), {roles.ADMIN_APPLICATIF})

    def test_deverrouillage_trace_dans_le_journal(self):
        for _ in range(5):
            journaliser(Action.ECHEC_CONNEXION, username="agent", resultat=AuditLog.Resultat.ECHEC)
        self.assertTrue(est_verrouille("agent"))
        self.assertTrue(self.client.get(f"{URL}{self.agent.pk}/").data["verrouille"])

        reponse = self.client.post(f"{URL}{self.agent.pk}/deverrouiller/", {}, format="json")
        self.assertEqual(reponse.status_code, 200)
        self.assertFalse(reponse.data["verrouille"])
        self.assertFalse(est_verrouille("agent"))
        self.assertTrue(
            AuditLog.objects.filter(
                nouvelle_valeur__deverrouillage="agent", username_snapshot="admin_app"
            ).exists()
        )

        journaliser(Action.ECHEC_CONNEXION, username="agent", resultat=AuditLog.Resultat.ECHEC)
        self.assertFalse(est_verrouille("agent"))  # le décompte repart de zéro
        reponse = self.client.post(f"{URL}{self.agent.pk}/deverrouiller/", {}, format="json")
        self.assertEqual(reponse.status_code, 400)  # n'est plus verrouillé
