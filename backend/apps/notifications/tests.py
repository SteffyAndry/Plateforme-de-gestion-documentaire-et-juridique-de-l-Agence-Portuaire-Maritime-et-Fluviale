from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Service, Utilisateur
from apps.ged.models import Document
from apps.referentiels.models import NiveauConfidentialite, TypeDocument

from .models import Notification
from .services import marquer_comme_lue, non_lues, notifier


class NotificationTests(TestCase):
    def setUp(self):
        self.user = Utilisateur.objects.create_user("resp", "resp@apmf.local", "motdepasse-long-1")
        self.autre = Utilisateur.objects.create_user("autre", "autre@apmf.local", "motdepasse-long-2")

    def test_notification_creee_non_lue(self):
        n = notifier(self.user, Notification.Type.DOCUMENT_A_VALIDER, "Un texte attend votre validation")
        self.assertFalse(n.lue)
        self.assertFalse(n.email_envoye)
        self.assertIsNone(n.lue_le)

    def test_notification_liee_a_un_objet(self):
        service = Service.objects.create(code="SJ", libelle="SJ", niveau="SERVICE")
        document = Document.objects.create(
            titre="Texte",
            type_document=TypeDocument.objects.get(code="note"),
            service=service,
            proprietaire=self.user,
            niveau_confidentialite=NiveauConfidentialite.objects.get(code="interne"),
        )
        n = notifier(self.user, Notification.Type.DOCUMENT_PUBLIE, "Publié", objet=document)
        self.assertEqual(n.objet_type, "ged.document")
        self.assertEqual(n.objet_id, str(document.public_id))

    def test_marquer_comme_lue(self):
        n = notifier(self.user, Notification.Type.DOCUMENT_REJETE, "Rejeté")
        marquer_comme_lue(n)
        n.refresh_from_db()
        self.assertTrue(n.lue)
        self.assertIsNotNone(n.lue_le)

    def test_non_lues_par_destinataire(self):
        notifier(self.user, Notification.Type.ECHEANCE, "A")
        deja_lue = notifier(self.user, Notification.Type.ECHEANCE, "B")
        marquer_comme_lue(deja_lue)
        notifier(self.autre, Notification.Type.ECHEANCE, "C")
        self.assertEqual(non_lues(self.user).count(), 1)

    def test_etat_lu_incoherent_refuse(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Notification.objects.create(
                destinataire=self.user, type="ECHEANCE", message="x", lue=True
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Notification.objects.create(
                destinataire=self.user, type="ECHEANCE", message="x", lue=False, lue_le=timezone.now()
            )
