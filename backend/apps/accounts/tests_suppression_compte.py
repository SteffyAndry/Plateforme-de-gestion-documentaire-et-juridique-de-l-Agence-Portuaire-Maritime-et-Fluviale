from apps.accounts.models import AppareilTOTP, CodeSecours
from apps.audit.models import AuditLog

from . import tests_administration as base


class SuppressionLogiqueTests(base.BaseAdministration):
    motif = "Suppression demandée après vérification administrative."

    def poster_suppression(self, cible, **extra):
        charge = {
            "motif": self.motif,
            "confirmation": True,
        }
        charge.update(extra)
        return self.client.post(
            f"{base.URL}{cible.pk}/supprimer/",
            charge,
            format="json",
        )

    def test_suppression_autre_compte_anonymise_et_journalise(self):
        AppareilTOTP.objects.create(
            utilisateur=self.agent,
            secret_chiffre="secret-chiffre-test",
        )
        CodeSecours.objects.create(
            utilisateur=self.agent,
            empreinte="a" * 64,
        )

        reponse = self.poster_suppression(self.agent)

        self.assertEqual(reponse.status_code, 200)
        self.assertFalse(reponse.data["session_terminee"])

        self.agent.refresh_from_db()
        self.assertIsNotNone(self.agent.supprime_le)
        self.assertFalse(self.agent.is_active)
        self.assertFalse(self.agent.has_usable_password())
        self.assertEqual(self.agent.first_name, "")
        self.assertEqual(self.agent.last_name, "")
        self.assertEqual(self.agent.matricule, "")
        self.assertIsNone(self.agent.service_id)
        self.assertEqual(self.agent.photo_profil, "")
        self.assertEqual(self.agent.mot_de_passe_secondaire, "")
        self.assertFalse(self.agent.groups.exists())

        self.assertFalse(
            AppareilTOTP.objects.filter(utilisateur=self.agent).exists()
        )
        self.assertFalse(
            CodeSecours.objects.filter(utilisateur=self.agent).exists()
        )

        evenement = AuditLog.objects.get(
            action=base.Action.SUPPRESSION_LOGIQUE,
            objet_type="accounts.utilisateur",
            objet_id=str(self.agent.pk),
        )
        self.assertEqual(evenement.utilisateur_id, self.admin.pk)
        self.assertEqual(evenement.username_snapshot, "admin_app")
        self.assertEqual(evenement.ancienne_valeur["username"], "agent")
        self.assertEqual(evenement.nouvelle_valeur["motif"], self.motif)
        self.assertFalse(evenement.nouvelle_valeur["compte_propre"])

        self.assertEqual(
            self.client.get(f"{base.URL}{self.agent.pk}/").status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"{base.URL}{self.agent.pk}/reactiver/", {}, format="json"
            ).status_code,
            404,
        )

        identifiants = [
            compte["id"]
            for compte in self.client.get(base.URL).data["results"]
        ]
        self.assertNotIn(self.agent.pk, identifiants)

    def test_auto_suppression_ferme_la_session(self):
        reponse = self.poster_suppression(self.admin)

        self.assertEqual(reponse.status_code, 200)
        self.assertTrue(reponse.data["session_terminee"])

        self.admin.refresh_from_db()
        self.assertIsNotNone(self.admin.supprime_le)
        self.assertFalse(self.admin.is_active)
        self.assertFalse(self.admin.groups.exists())
        self.assertFalse(self.admin.has_usable_password())

        evenement = AuditLog.objects.get(
            action=base.Action.SUPPRESSION_LOGIQUE,
            objet_type="accounts.utilisateur",
            objet_id=str(self.admin.pk),
        )
        self.assertEqual(evenement.username_snapshot, "admin_app")
        self.assertEqual(evenement.ancienne_valeur["username"], "admin_app")
        self.assertTrue(evenement.nouvelle_valeur["compte_propre"])
        self.assertEqual(evenement.nouvelle_valeur["motif"], self.motif)

    def test_motif_et_confirmation_obligatoires(self):
        cas = (
            {"motif": "   ", "confirmation": True},
            {"motif": self.motif, "confirmation": False},
        )

        for charge in cas:
            with self.subTest(charge=charge):
                reponse = self.client.post(
                    f"{base.URL}{self.agent.pk}/supprimer/",
                    charge,
                    format="json",
                )
                self.assertEqual(reponse.status_code, 400)

        self.agent.refresh_from_db()
        self.assertIsNone(self.agent.supprime_le)
        self.assertTrue(self.agent.is_active)

    def test_seul_admin_app_peut_supprimer(self):
        for acteur in (self.admin_sys, self.agent, self.responsable):
            with self.subTest(acteur=acteur.username):
                self.client.force_authenticate(acteur)
                reponse = self.poster_suppression(self.agent)
                self.assertEqual(reponse.status_code, 403)

        self.client.force_authenticate(self.admin)
        self.agent.refresh_from_db()
        self.assertIsNone(self.agent.supprime_le)
        self.assertTrue(self.agent.is_active)

    def test_admin_sys_et_superutilisateur_proteges(self):
        superuser = base.Utilisateur.objects.create_user(
            username="superuser_protege",
            email="superuser.protege@apmf.local",
            password="Mot-de-passe-test-solide-2026",
            is_superuser=True,
        )

        for cible in (self.admin_sys, superuser):
            with self.subTest(cible=cible.username):
                reponse = self.poster_suppression(cible)
                self.assertEqual(reponse.status_code, 400)
                cible.refresh_from_db()
                self.assertTrue(cible.is_active)
                self.assertIsNone(cible.supprime_le)
