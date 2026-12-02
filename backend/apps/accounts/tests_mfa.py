import pyotp

from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from rest_framework.test import APIClient

from . import mfa, roles
from .models import AppareilTOTP, CodeSecours, Utilisateur


MOT_DE_PASSE_TEST = "JDoc-Test-MFA-2026-Securise!"


@override_settings(MFA_ADMIN_OBLIGATOIRE=True)
class MFATests(TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        # Représente le compte APMF : superutilisateur sans rôle admin_app/admin_sys.
        # Les rôles admin_app et admin_sys sont désormais couverts par tests_double_mdp.py.
        cls.admin = Utilisateur.objects.create_user(
            "admin_mfa_test",
            "admin_mfa_test@apmf.local",
            MOT_DE_PASSE_TEST,
        )
        cls.admin.is_superuser = True
        cls.admin.is_staff = True
        cls.admin.save(update_fields=["is_superuser", "is_staff"])

        cls.agent = Utilisateur.objects.create_user(
            "agent_mfa_test",
            "agent_mfa_test@apmf.local",
            MOT_DE_PASSE_TEST,
        )
        groupe_agent, _ = Group.objects.get_or_create(
            name=roles.AGENT_APMF
        )
        cls.agent.groups.add(groupe_agent)

    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def connecter(self, utilisateur=None):
        utilisateur = utilisateur or self.admin
        return self.client.post(
            reverse("api-login"),
            {
                "username": utilisateur.get_username(),
                "password": MOT_DE_PASSE_TEST,
            },
            format="json",
        )

    def creer_appareil_confirme(self, utilisateur=None):
        utilisateur = utilisateur or self.admin
        secret = pyotp.random_base32()

        appareil = AppareilTOTP.objects.create(
            utilisateur=utilisateur,
            secret_chiffre=mfa.chiffrer(secret),
            confirme=True,
        )
        return appareil, secret

    def test_connexion_normale_quand_mfa_non_obligatoire(self):
        with self.settings(MFA_ADMIN_OBLIGATOIRE=False):
            reponse = self.connecter()

        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertNotIn("mfa", reponse.data)
        self.assertEqual(
            str(self.client.session.get("_auth_user_id")),
            str(self.admin.pk),
        )
        self.assertNotIn("mfa_ok", self.client.session)

    def test_agent_non_administrateur_non_bloque_par_mfa(self):
        reponse = self.connecter(self.agent)

        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertNotIn("mfa", reponse.data)
        self.assertEqual(
            str(self.client.session.get("_auth_user_id")),
            str(self.agent.pk),
        )

    def test_connexion_admin_demarre_activation_sans_ouvrir_session(self):
        reponse = self.connecter()

        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(reponse.data.get("mfa"), "activation")

        session = self.client.session
        attente = session.get(mfa.CLE_SESSION)

        self.assertIsInstance(attente, dict)
        self.assertEqual(attente.get("uid"), self.admin.pk)
        self.assertNotIn("_auth_user_id", session)
        self.assertNotIn("mfa_ok", session)

    def test_activation_totp_genere_dix_codes_de_secours(self):
        connexion = self.connecter()
        self.assertEqual(connexion.status_code, 200, connexion.data)
        self.assertEqual(connexion.data.get("mfa"), "activation")

        preparation = self.client.post(
            reverse("api-mfa-activation"),
            {},
            format="json",
        )

        self.assertEqual(preparation.status_code, 200, preparation.data)
        self.assertIn("secret", preparation.data)
        self.assertIn("qr", preparation.data)

        secret = preparation.data["secret"]
        self.assertNotEqual(
            AppareilTOTP.objects.get(utilisateur=self.admin).secret_chiffre,
            secret,
        )

        code = pyotp.TOTP(secret, interval=mfa.PAS).now()

        confirmation = self.client.post(
            reverse("api-mfa-activation-confirmer"),
            {"code": code},
            format="json",
        )

        self.assertEqual(
            confirmation.status_code,
            200,
            confirmation.data,
        )
        self.assertEqual(len(confirmation.data["codes_secours"]), 10)
        self.assertEqual(
            len(set(confirmation.data["codes_secours"])),
            10,
        )

        appareil = AppareilTOTP.objects.get(utilisateur=self.admin)
        self.assertTrue(appareil.confirme)
        self.assertIsNotNone(appareil.confirme_le)
        self.assertEqual(
            mfa.dechiffrer(appareil.secret_chiffre),
            secret,
        )

        codes_stockes = CodeSecours.objects.filter(
            utilisateur=self.admin
        )
        self.assertEqual(codes_stockes.count(), 10)

        for code_secours in confirmation.data["codes_secours"]:
            empreinte = mfa._empreinte_code(code_secours)
            self.assertTrue(
                codes_stockes.filter(empreinte=empreinte).exists()
            )

        self.assertEqual(
            str(self.client.session.get("_auth_user_id")),
            str(self.admin.pk),
        )
        self.assertTrue(self.client.session.get("mfa_ok"))

    def test_activation_refuse_un_code_totp_invalide(self):
        self.connecter()

        preparation = self.client.post(
            reverse("api-mfa-activation"),
            {},
            format="json",
        )
        self.assertEqual(preparation.status_code, 200, preparation.data)

        reponse = self.client.post(
            reverse("api-mfa-activation-confirmer"),
            {"code": "INVALIDE"},
            format="json",
        )

        self.assertEqual(reponse.status_code, 401, reponse.data)
        self.assertFalse(
            AppareilTOTP.objects.get(
                utilisateur=self.admin
            ).confirme
        )
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertNotIn("mfa_ok", self.client.session)

    def test_verification_totp_reussie_et_rejeu_refuse(self):
        appareil, secret = self.creer_appareil_confirme()

        connexion = self.connecter()
        self.assertEqual(connexion.status_code, 200, connexion.data)
        self.assertEqual(connexion.data.get("mfa"), "verification")
        self.assertNotIn("_auth_user_id", self.client.session)

        code = pyotp.TOTP(secret, interval=mfa.PAS).now()

        reponse = self.client.post(
            reverse("api-mfa-verifier"),
            {"code": code},
            format="json",
        )

        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertTrue(self.client.session.get("mfa_ok"))
        self.assertEqual(
            str(self.client.session.get("_auth_user_id")),
            str(self.admin.pk),
        )

        # Le même code ne doit plus être accepté après son utilisation.
        self.assertFalse(mfa.verifier_code(self.admin, code))

    def test_code_de_secours_est_a_usage_unique(self):
        codes = mfa.generer_codes_secours(self.admin)

        self.assertEqual(len(codes), 10)

        code = codes[0]
        empreinte = mfa._empreinte_code(code)
        ligne = CodeSecours.objects.get(
            utilisateur=self.admin,
            empreinte=empreinte,
        )

        self.assertNotEqual(ligne.empreinte, code)
        self.assertIsNone(ligne.utilise_le)

        self.assertTrue(mfa.utiliser_code_secours(self.admin, code))
        self.assertFalse(mfa.utiliser_code_secours(self.admin, code))

        ligne.refresh_from_db()
        self.assertIsNotNone(ligne.utilise_le)
        self.assertEqual(mfa.codes_restants(self.admin), 9)

    def test_annulation_efface_attente_mfa(self):
        self.connecter()
        self.assertIn(mfa.CLE_SESSION, self.client.session)

        annulation = self.client.post(
            reverse("api-mfa-annuler"),
            {},
            format="json",
        )

        self.assertEqual(annulation.status_code, 204)
        self.assertNotIn(mfa.CLE_SESSION, self.client.session)

        activation = self.client.post(
            reverse("api-mfa-activation"),
            {},
            format="json",
        )
        self.assertEqual(activation.status_code, 410, activation.data)

    def test_verrouille_apres_cinq_echecs_mfa_et_journalise(self):
        from apps.audit.models import AuditLog
        from apps.accounts.verrouillage import est_verrouille

        self.creer_appareil_confirme()

        connexion = self.connecter()
        self.assertEqual(connexion.status_code, 200, connexion.data)
        self.assertEqual(connexion.data.get("mfa"), "verification")

        url = reverse("api-mfa-verifier")

        # Les cinq premières tentatives doivent échouer individuellement.
        for numero in range(1, 6):
            with self.subTest(tentative=numero):
                reponse = self.client.post(
                    url,
                    {"code": "ABCDEF"},
                    format="json",
                )
                self.assertEqual(
                    reponse.status_code,
                    401,
                    reponse.data,
                )

        username = self.admin.get_username()

        self.assertTrue(est_verrouille(username))

        echecs = AuditLog.objects.filter(
            action=AuditLog.Action.ECHEC_CONNEXION,
            username_snapshot=username,
            resultat=AuditLog.Resultat.ECHEC,
            nouvelle_valeur={"mfa": "echec", "methode": "totp"},
        )

        self.assertEqual(echecs.count(), 5)

        # Une tentative supplémentaire doit être bloquée avant la vérification.
        reponse_verrouillee = self.client.post(
            url,
            {"code": "ABCDEF"},
            format="json",
        )

        self.assertEqual(
            reponse_verrouillee.status_code,
            429,
            reponse_verrouillee.data,
        )
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertNotIn("mfa_ok", self.client.session)

    def test_session_admin_sans_marqueur_mfa_est_refusee(self):
        self.client.force_login(
            self.admin,
            backend="apps.accounts.backends.BackendAvecExpiration",
        )

        self.assertNotIn("mfa_ok", self.client.session)

        reponse = self.client.get(reverse("api-moi"))

        self.assertIn(
            reponse.status_code,
            (401, 403),
            f"Une session admin sans MFA a obtenu HTTP {reponse.status_code}",
        )

    def test_activation_refusee_sans_etat_d_attente(self):
        reponse = self.client.post(
            reverse("api-mfa-activation"),
            {},
            format="json",
        )

        self.assertEqual(reponse.status_code, 410, reponse.data)
        self.assertNotIn(mfa.CLE_SESSION, self.client.session)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_verification_refuse_absence_ou_multiplicite_des_codes(self):
        self.creer_appareil_confirme()

        connexion = self.connecter()
        self.assertEqual(connexion.status_code, 200, connexion.data)
        self.assertEqual(connexion.data.get("mfa"), "verification")

        requetes_invalides = (
            {},
            {"code": "123456", "code_secours": "ABCDE-FGHIJ"},
        )

        for donnees in requetes_invalides:
            with self.subTest(donnees=donnees):
                reponse = self.client.post(
                    reverse("api-mfa-verifier"),
                    donnees,
                    format="json",
                )
                self.assertEqual(
                    reponse.status_code,
                    400,
                    reponse.data,
                )

        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertNotIn("mfa_ok", self.client.session)