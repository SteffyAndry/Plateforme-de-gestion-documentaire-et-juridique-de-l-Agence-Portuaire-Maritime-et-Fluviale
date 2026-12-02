from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.accounts.models import Service, Utilisateur
from apps.ged.models import Document
from apps.referentiels.models import NiveauConfidentialite, TypeDocument

from .models import WorkflowInstance, WorkflowTransition


class WorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        service = Service.objects.create(code="SJ", libelle="Service juridique", niveau="SERVICE")
        cls.user = Utilisateur.objects.create_user("agent", "agent@apmf.local", "motdepasse-long-1")
        cls.document = Document.objects.create(
            titre="Texte",
            type_document=TypeDocument.objects.get(code="texte_juridique"),
            service=service,
            proprietaire=cls.user,
            niveau_confidentialite=NiveauConfidentialite.objects.get(code="public"),
        )

    def creer_instance(self):
        return WorkflowInstance.objects.create(document=self.document, cree_par=self.user)

    def test_etat_initial_brouillon(self):
        self.assertEqual(self.creer_instance().etat, "BROUILLON")

    def test_une_seule_instance_par_document(self):
        self.creer_instance()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.creer_instance()

    def test_transition_enregistree(self):
        instance = self.creer_instance()
        WorkflowTransition.objects.create(
            instance=instance, etat_depart="BROUILLON", etat_arrivee="PREPARATION", acteur=self.user
        )
        self.assertEqual(instance.transitions.count(), 1)

    def test_transition_vers_le_meme_etat_refusee(self):
        instance = self.creer_instance()
        with self.assertRaises(IntegrityError), transaction.atomic():
            WorkflowTransition.objects.create(
                instance=instance, etat_depart="BROUILLON", etat_arrivee="BROUILLON", acteur=self.user
            )

    def test_transition_non_modifiable(self):
        instance = self.creer_instance()
        t = WorkflowTransition.objects.create(
            instance=instance, etat_depart="BROUILLON", etat_arrivee="PREPARATION", acteur=self.user
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            WorkflowTransition.objects.filter(pk=t.pk).update(commentaire="falsifie")

    def test_transition_non_supprimable(self):
        instance = self.creer_instance()
        t = WorkflowTransition.objects.create(
            instance=instance, etat_depart="BROUILLON", etat_arrivee="PREPARATION", acteur=self.user
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            WorkflowTransition.objects.filter(pk=t.pk).delete()
