from django.core import mail
from django.test import override_settings

from apps.notifications import evenements, services
from apps.notifications.models import Notification
from apps.workflow.tests_circuit import BaseCircuit

T = Notification.Type


class NotificationsDuCircuitTests(BaseCircuit):
    def recues(self, utilisateur, type_=None):
        notifications = Notification.objects.filter(destinataire=utilisateur)
        return notifications.filter(type=type_) if type_ else notifications

    def test_la_soumission_previent_le_service_juridique(self):
        document = self.deposer_texte("Arrêté A")
        self.creer_fiche(document)
        self.avancer(document, "preparer", "soumettre")
        recue = self.recues(self.responsable, T.DOCUMENT_A_VALIDER).get()
        self.assertIn("Arrêté A", recue.message)
        self.assertIn("vérification", recue.message)
        self.assertEqual(recue.objet_id, str(document.public_id))
        self.assertFalse(recue.lue)
        self.assertEqual(self.recues(self.juriste).count(), 0)  # l'auteur de l'action n'est pas notifié

    def test_la_fin_de_verification_previent_le_responsable(self):
        document = self.jusqu_a_validation()
        messages = list(self.recues(self.responsable, T.DOCUMENT_A_VALIDER).values_list("message", flat=True))
        self.assertEqual(len(messages), 2)
        self.assertTrue(any("attend votre validation" in m for m in messages))

    def test_le_retour_pour_correction_previent_l_auteur_avec_le_motif(self):
        document = self.jusqu_a_validation()
        self.agir("retourner", document, self.responsable, "Source à préciser")
        recue = self.recues(self.juriste, T.DOCUMENT_REJETE).get()
        self.assertIn("Source à préciser", recue.message)
        self.assertEqual(self.recues(self.responsable, T.DOCUMENT_REJETE).count(), 0)

    def test_la_publication_previent_l_auteur(self):
        self.texte_publie()
        recue = self.recues(self.juriste, T.DOCUMENT_PUBLIE).get()
        self.assertIn("publié", recue.message)
        self.assertEqual(self.recues(self.responsable, T.DOCUMENT_PUBLIE).count(), 0)

    def test_le_retrait_previent_une_seule_fois_avec_le_motif(self):
        document = self.texte_publie()
        self.agir("retirer", document, self.responsable, "Erreur de transcription")
        recue = self.recues(self.juriste, T.DOCUMENT_RETIRE).get()
        self.assertIn("Erreur de transcription", recue.message)

    def test_un_agent_sans_droit_ne_recoit_jamais_rien(self):
        document = self.texte_publie()
        self.agir("retirer", document, self.responsable, "Retrait de test")
        self.assertEqual(self.recues(self.agent).count(), 0)
        self.assertEqual(self.recues(self.autre).count(), 0)

    def test_une_action_sans_regle_ne_notifie_personne(self):
        document = self.deposer_texte()
        self.creer_fiche(document)
        self.agir("preparer", document)
        self.assertEqual(Notification.objects.count(), 0)

    def test_email_envoye_quand_l_option_est_activee(self):
        notification = services.notifier(self.responsable, T.DOCUMENT_A_VALIDER, "Un texte attend.")
        with override_settings(NOTIFICATIONS_EMAIL_ACTIVES=True):
            self.assertTrue(services.envoyer_email(notification))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["responsable@apmf.local"])
        self.assertIn("Document à valider", mail.outbox[0].subject)
        notification.refresh_from_db()
        self.assertTrue(notification.email_envoye)

    def test_aucun_email_quand_l_option_est_desactivee(self):
        notification = services.notifier(self.responsable, T.DOCUMENT_A_VALIDER, "Un texte attend.")
        self.assertFalse(services.envoyer_email(notification))
        self.assertEqual(len(mail.outbox), 0)
    def test_suppression_definitive_notifie_les_parties_sans_lien(self):
        document = self.texte_publie()

        notifications = evenements.declencher_suppression(
            document,
            self.responsable,
            "Décision autorisée après examen de conservation",
        )

        self.assertGreaterEqual(len(notifications), 1)

        recue = self.recues(
            self.juriste,
            T.DOCUMENT_SUPPRIME,
        ).get()

        self.assertIn("supprimé définitivement", recue.message)
        self.assertIn("Décision autorisée après examen de conservation", recue.message)
        self.assertEqual(recue.objet_type, "")
        self.assertEqual(recue.objet_id, "")
        self.assertFalse(recue.lue)
        self.assertFalse(
            self.recues(self.responsable, T.DOCUMENT_SUPPRIME).exists()
        )

    def test_agent_juridique_ne_peut_pas_declencher_notification_suppression(self):
        document = self.texte_publie()

        with self.assertRaises(PermissionError):
            evenements.declencher_suppression(
                document,
                self.juriste,
                "Tentative non autorisée",
            )

        self.assertFalse(Notification.objects.filter(
            type=T.DOCUMENT_SUPPRIME
        ).exists())

    def test_notification_suppression_fonctionne_document_non_juridique(self):
        from apps.juridique.models import TexteJuridique

        document = self.deposer_texte("Document GED standard")
        document.est_juridique = False
        document.save(update_fields=["est_juridique"])
        document.refresh_from_db()

        # Un document standard ne possède pas de TexteJuridique, mais sa
        # notification de suppression reste nécessaire et ne conserve aucun lien.
        self.assertFalse(TexteJuridique.objects.filter(document=document).exists())
        notifications = evenements.declencher_suppression(
            document,
            self.responsable,
            "Test de notification GED standard",
        )

        self.assertGreaterEqual(len(notifications), 1)
        recue = self.recues(self.juriste, T.DOCUMENT_SUPPRIME).get()
        self.assertIn("document", recue.message.lower())
        self.assertIn(document.titre, recue.message)
        self.assertIn("Test de notification GED standard", recue.message)
        self.assertEqual(recue.objet_type, "")
        self.assertEqual(recue.objet_id, "")
        self.assertFalse(recue.lue)
    @override_settings(NOTIFICATIONS_EMAIL_ACTIVES=True)
    def test_les_emails_partent_apres_validation_de_la_transaction(self):
        document = self.deposer_texte()
        self.creer_fiche(document)
        self.agir("preparer", document)
        with self.captureOnCommitCallbacks(execute=True):
            self.agir("soumettre", document)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["responsable@apmf.local"])
        self.assertTrue(Notification.objects.get(destinataire=self.responsable).email_envoye)
