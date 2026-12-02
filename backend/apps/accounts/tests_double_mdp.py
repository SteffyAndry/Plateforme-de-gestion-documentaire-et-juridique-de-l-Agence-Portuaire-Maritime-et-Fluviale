import pyotp

from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from rest_framework.test import APIClient

from apps.accounts import double_mdp, mfa, roles
from apps.accounts.models import AppareilTOTP, Utilisateur
from apps.audit.models import AuditLog
from apps.accounts.verrouillage import est_verrouille

MOT_PRINCIPAL = "Premier-Mdp-JDoc-2026!"
MOT_SECONDAIRE = "Az7!mQ2#pL9x"


@override_settings(MFA_ADMIN_OBLIGATOIRE=True)
class DoubleMotDePasseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_app = Utilisateur.objects.create_user(
            "admin_app_test",
            "admin_app_test@apmf.local",
            MOT_PRINCIPAL,
        )
        groupe, _ = Group.objects.get_or_create(name=roles.ADMIN_APPLICATIF)
        cls.admin_app.groups.add(groupe)

        cls.admin_sys = Utilisateur.objects.create_user(
            "admin_sys_test",
            "admin_sys_test@apmf.local",
            MOT_PRINCIPAL,
        )
        groupe, _ = Group.objects.get_or_create(name=roles.ADMIN_SYSTEME)
        cls.admin_sys.groups.add(groupe)

        cls.agent = Utilisateur.objects.create_user(
            "agent_double_test",
            "agent_double_test@apmf.local",
            MOT_PRINCIPAL,
        )
        groupe, _ = Group.objects.get_or_create(name=roles.AGENT_APMF)
        cls.agent.groups.add(groupe)

        cls.apmf = Utilisateur.objects.create_user(
            "apmf_double_test",
            "apmf_double_test@apmf.local",
            MOT_PRINCIPAL,
        )
        cls.apmf.is_superuser = True
        cls.apmf.is_staff = True
        cls.apmf.save(update_fields=["is_superuser", "is_staff"])

    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def connecter(self, utilisateur):
        return self.client.post(
            reverse("api-login"),
            {
                "username": utilisateur.get_username(),
                "password": MOT_PRINCIPAL,
            },
            format="json",
        )

    def configurer_second(self, valeur=MOT_SECONDAIRE):
        return self.client.post(
            reverse("api-mdp-secondaire-configurer"),
            {
                "nouveau": valeur,
                "confirmation": valeur,
            },
            format="json",
        )

    def verifier_second(self, valeur=MOT_SECONDAIRE):
        return self.client.post(
            reverse("api-mdp-secondaire-verifier"),
            {"password": valeur},
            format="json",
        )

    def test_admin_app_configure_second_mot_de_passe_sans_ouvrir_session(self):
        connexion = self.connecter(self.admin_app)

        self.assertEqual(connexion.status_code, 200, connexion.data)
        self.assertEqual(connexion.data.get("double_mdp"), "configuration")

        session = self.client.session
        self.assertIsInstance(session.get(double_mdp.CLE_SESSION), dict)
        self.assertNotIn("_auth_user_id", session)
        self.assertNotIn("double_mdp_ok", session)
        self.assertNotIn("mfa_ok", session)

        configuration = self.configurer_second()

        self.assertEqual(configuration.status_code, 200, configuration.data)

        self.admin_app.refresh_from_db()
        self.assertTrue(
            check_password(
                MOT_SECONDAIRE,
                self.admin_app.mot_de_passe_secondaire,
            )
        )
        self.assertNotEqual(
            self.admin_app.mot_de_passe_secondaire,
            MOT_SECONDAIRE,
        )

        session = self.client.session
        self.assertEqual(
            str(session.get("_auth_user_id")),
            str(self.admin_app.pk),
        )
        self.assertTrue(session.get("double_mdp_ok"))
        self.assertNotIn("mfa_ok", session)

        self.assertEqual(
            self.client.get(reverse("api-moi")).status_code,
            200,
        )

    def test_admin_sys_verifie_le_second_mot_de_passe_a_la_connexion_suivante(self):
        self.admin_sys.mot_de_passe_secondaire = make_password(MOT_SECONDAIRE)
        self.admin_sys.save(update_fields=["mot_de_passe_secondaire"])

        connexion = self.connecter(self.admin_sys)

        self.assertEqual(connexion.status_code, 200, connexion.data)
        self.assertEqual(connexion.data.get("double_mdp"), "verification")
        self.assertNotIn("_auth_user_id", self.client.session)

        mauvais = self.verifier_second("Mauvais-MDP-2026!")
        self.assertEqual(mauvais.status_code, 401, mauvais.data)
        self.assertNotIn("_auth_user_id", self.client.session)

        correct = self.verifier_second()
        self.assertEqual(correct.status_code, 200, correct.data)
        self.assertEqual(
            str(self.client.session.get("_auth_user_id")),
            str(self.admin_sys.pk),
        )
        self.assertTrue(self.client.session.get("double_mdp_ok"))

    def test_agent_conserve_une_connexion_a_un_seul_mot_de_passe(self):
        connexion = self.connecter(self.agent)

        self.assertEqual(connexion.status_code, 200, connexion.data)
        self.assertNotIn("double_mdp", connexion.data)
        self.assertNotIn("mfa", connexion.data)
        self.assertEqual(
            str(self.client.session.get("_auth_user_id")),
            str(self.agent.pk),
        )
        self.assertNotIn("double_mdp_ok", self.client.session)

    def test_apmf_conserve_le_circuit_totp(self):
        connexion = self.connecter(self.apmf)

        self.assertEqual(connexion.status_code, 200, connexion.data)
        self.assertEqual(connexion.data.get("mfa"), "activation")
        self.assertNotIn("double_mdp", connexion.data)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_admin_avec_totp_ancien_est_oriente_vers_le_second_mot_de_passe(self):
        AppareilTOTP.objects.create(
            utilisateur=self.admin_app,
            secret_chiffre=mfa.chiffrer(pyotp.random_base32()),
            confirme=True,
        )

        connexion = self.connecter(self.admin_app)

        self.assertEqual(connexion.status_code, 200, connexion.data)
        self.assertEqual(connexion.data.get("double_mdp"), "configuration")
        self.assertNotIn("mfa", connexion.data)

        appareil = AppareilTOTP.objects.get(utilisateur=self.admin_app)
        self.assertTrue(appareil.confirme)

    def test_role_administrateur_attribue_ulterieurement_declenche_configuration(self):
        groupe, _ = Group.objects.get_or_create(name=roles.ADMIN_APPLICATIF)
        self.agent.groups.add(groupe)

        connexion = self.connecter(self.agent)

        self.assertEqual(connexion.status_code, 200, connexion.data)
        self.assertEqual(connexion.data.get("double_mdp"), "configuration")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_second_mot_de_passe_doit_etre_different_du_premier(self):
        connexion = self.connecter(self.admin_app)
        self.assertEqual(connexion.data.get("double_mdp"), "configuration")

        reponse = self.configurer_second(MOT_PRINCIPAL)

        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.admin_app.refresh_from_db()
        self.assertFalse(self.admin_app.mot_de_passe_secondaire)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_annulation_efface_l_etat_d_attente(self):
        connexion = self.connecter(self.admin_app)
        self.assertEqual(connexion.data.get("double_mdp"), "configuration")

        annulation = self.client.post(
            reverse("api-mdp-secondaire-annuler"),
            {},
            format="json",
        )

        self.assertEqual(annulation.status_code, 204)
        self.assertNotIn(double_mdp.CLE_SESSION, self.client.session)

        configuration = self.configurer_second()
        self.assertEqual(configuration.status_code, 410)

    def test_cinq_echecs_second_mot_de_passe_verrouillent_et_journalisent(self):
        self.admin_sys.mot_de_passe_secondaire = make_password(MOT_SECONDAIRE)
        self.admin_sys.save(update_fields=["mot_de_passe_secondaire"])

        connexion = self.connecter(self.admin_sys)
        self.assertEqual(connexion.data.get("double_mdp"), "verification")

        url = reverse("api-mdp-secondaire-verifier")

        for _ in range(5):
            reponse = self.client.post(
                url,
                {"password": "Mauvais-MDP-2026!"},
                format="json",
            )
            self.assertEqual(reponse.status_code, 401, reponse.data)

        username = self.admin_sys.get_username()
        self.assertTrue(est_verrouille(username))

        echecs = AuditLog.objects.filter(
            action=AuditLog.Action.ECHEC_CONNEXION,
            username_snapshot=username,
            resultat=AuditLog.Resultat.ECHEC,
            nouvelle_valeur={"double_mdp": "echec"},
        )
        self.assertEqual(echecs.count(), 5)

        reponse = self.client.post(
            url,
            {"password": MOT_SECONDAIRE},
            format="json",
        )
        self.assertEqual(reponse.status_code, 429, reponse.data)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_session_admin_sans_marqueur_second_mot_de_passe_est_refusee(self):
        self.client.force_login(
            self.admin_app,
            backend="apps.accounts.backends.BackendAvecExpiration",
        )

        self.assertNotIn("double_mdp_ok", self.client.session)

        reponse = self.client.get(reverse("api-moi"))
        self.assertIn(reponse.status_code, (401, 403))

    def test_activation_refusee_sans_etat_d_attente(self):
        reponse = self.configurer_second()
        self.assertEqual(reponse.status_code, 410)
        self.assertNotIn("_auth_user_id", self.client.session)

    def changer_secondaire(self, actuel=MOT_SECONDAIRE,
                           nouveau="Qx8!vN2#cP5z", confirmation=None):
        if confirmation is None:
            confirmation = nouveau

        return self.client.post(
            reverse("api-mdp-secondaire-changer"),
            {
                "actuel": actuel,
                "nouveau": nouveau,
                "confirmation": confirmation,
            },
            format="json",
        )

    def preparer_admin_secondaire(self, utilisateur=None):
        utilisateur = utilisateur or self.admin_app
        utilisateur.mot_de_passe_secondaire = make_password(MOT_SECONDAIRE)
        utilisateur.save(update_fields=["mot_de_passe_secondaire"])
        self.client.force_authenticate(utilisateur)
        return utilisateur

    def test_admin_peut_modifier_son_mot_de_passe_secondaire(self):
        utilisateur = self.preparer_admin_secondaire(self.admin_app)
        nouveau = "Qx8!vN2#cP5z"

        reponse = self.changer_secondaire(nouveau=nouveau)

        self.assertEqual(reponse.status_code, 200, reponse.data)

        utilisateur.refresh_from_db()
        self.assertTrue(check_password(
            nouveau, utilisateur.mot_de_passe_secondaire
        ))
        self.assertFalse(double_mdp.verifier(utilisateur, MOT_SECONDAIRE))
        self.assertTrue(utilisateur.check_password(MOT_PRINCIPAL))

        self.assertTrue(
            AuditLog.objects.filter(
                action=AuditLog.Action.MODIFICATION,
                username_snapshot=utilisateur.username,
                nouvelle_valeur={"double_mdp": "modifie"},
            ).exists()
        )

    def test_ancien_secondaire_superieur_a_12_caracteres_est_accepte(self):
        utilisateur = self.preparer_admin_secondaire(self.admin_app)

        ancien_long = "Ancien-Secondaire-Long-2026!"
        utilisateur.mot_de_passe_secondaire = make_password(ancien_long)
        utilisateur.save(update_fields=["mot_de_passe_secondaire"])

        nouveau = "Qx8!vN2#cP5z"
        reponse = self.changer_secondaire(
            actuel=ancien_long,
            nouveau=nouveau,
        )

        self.assertEqual(reponse.status_code, 200, reponse.data)

        utilisateur.refresh_from_db()
        self.assertTrue(double_mdp.verifier(utilisateur, nouveau))

    def test_mauvais_secondaire_actuel_est_refuse_et_journalise(self):
        utilisateur = self.preparer_admin_secondaire(self.admin_app)

        reponse = self.changer_secondaire(actuel="Mauvais-MDP-2026!")

        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertIn("actuel", reponse.data)

        utilisateur.refresh_from_db()
        self.assertTrue(double_mdp.verifier(utilisateur, MOT_SECONDAIRE))

        self.assertTrue(
            AuditLog.objects.filter(
                action=AuditLog.Action.ECHEC_CONNEXION,
                username_snapshot=utilisateur.username,
                resultat=AuditLog.Resultat.ECHEC,
                nouvelle_valeur={"double_mdp": "echec"},
            ).exists()
        )

    def test_confirmation_differente_est_refusee(self):
        utilisateur = self.preparer_admin_secondaire(self.admin_app)

        reponse = self.changer_secondaire(
            nouveau="Qx8!vN2#cP5z",
            confirmation="Autre-MDP-2026",
        )

        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertIn("confirmation", reponse.data)

        utilisateur.refresh_from_db()
        self.assertTrue(double_mdp.verifier(utilisateur, MOT_SECONDAIRE))

    def test_nouveau_secondaire_doit_etre_different_de_l_ancien(self):
        utilisateur = self.preparer_admin_secondaire(self.admin_app)

        reponse = self.changer_secondaire(
            nouveau=MOT_SECONDAIRE,
            confirmation=MOT_SECONDAIRE,
        )

        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertIn("nouveau", reponse.data)

        utilisateur.refresh_from_db()
        self.assertTrue(double_mdp.verifier(utilisateur, MOT_SECONDAIRE))

    def test_agent_apmf_ne_peut_pas_modifier_un_second_mot_de_passe(self):
        self.client.force_authenticate(self.agent)

        reponse = self.changer_secondaire()

        self.assertEqual(reponse.status_code, 403, reponse.data)

    def test_admin_sans_secondaire_configure_ne_peut_pas_le_modifier(self):
        self.client.force_authenticate(self.admin_sys)

        reponse = self.changer_secondaire()

        self.assertEqual(reponse.status_code, 409, reponse.data)

    def test_cinq_echecs_de_changement_verrouillent_le_compte(self):
        utilisateur = self.preparer_admin_secondaire(self.admin_sys)

        for _ in range(5):
            reponse = self.changer_secondaire(actuel="Mauvais-MDP-2026!")
            self.assertEqual(reponse.status_code, 400, reponse.data)

        self.assertTrue(est_verrouille(utilisateur.get_username()))

        reponse = self.changer_secondaire()
        self.assertEqual(reponse.status_code, 429, reponse.data)

        utilisateur.refresh_from_db()
        self.assertTrue(double_mdp.verifier(utilisateur, MOT_SECONDAIRE))
