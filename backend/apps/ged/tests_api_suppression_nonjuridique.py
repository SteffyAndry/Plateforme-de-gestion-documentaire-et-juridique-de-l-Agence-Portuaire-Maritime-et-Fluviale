import uuid
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient

from apps.ged import services as ged_services
from apps.ged.models import Document, FichierPurgeEnAttente
from apps.ged.tests_depot import televerse
from apps.indexation.tests_traitement import pdf_avec_texte
from apps.juridique.models import TexteJuridique
from apps.notifications.models import Notification
from apps.referentiels.models import (
    NiveauConfidentialite,
    RegleConservation,
    TypeDocument,
)
from apps.workflow.tests_circuit import BaseCircuit


class SuppressionNonJuridiqueAPITests(BaseCircuit):
    def setUp(self):
        super().setUp()
        self.client = APIClient()

    def creer_document_non_juridique_eligible(self):
        identifiant = uuid.uuid4().hex
        version = ged_services.deposer_document(
            auteur=self.juriste,
            fichier=televerse(
                f"note-api-{identifiant}.pdf",
                pdf_avec_texte(f"Note de test non juridique {identifiant}"),
            ),
            champs={
                "titre": f"Note non juridique {identifiant}",
                "type_document": TypeDocument.objects.get(code="note"),
                "service": self.service_a,
                "niveau_confidentialite": NiveauConfidentialite.objects.get(code="public"),
                "est_juridique": False,
            },
        )
        document = version.document

        regle = RegleConservation.objects.create(
            code=f"purge_nonjur_{identifiant[:20]}",
            libelle="Règle de destruction réservée au test",
            description="Règle exclusivement utilisée par le test automatisé.",
            actif=True,
            duree_mois=120,
            sort_final=RegleConservation.SortFinal.DESTRUCTION,
        )
        Document.objects.filter(pk=document.pk).update(
            regle_conservation=regle,
            conservation_jusqua=timezone.localdate() - timedelta(days=1),
        )
        return Document.objects.get(pk=document.pk)

    def test_diagnostic_et_purge_api_document_non_juridique_sans_fiche(self):
        document = self.creer_document_non_juridique_eligible()
        public_id = document.public_id
        self.assertFalse(TexteJuridique.objects.filter(document=document).exists())

        url = f"/api/documents/{public_id}/suppression-definitive/"
        self.client.force_authenticate(self.responsable)

        diagnostic = self.client.get(url)
        self.assertEqual(diagnostic.status_code, 200, diagnostic.data)
        self.assertTrue(diagnostic.data["eligible"], diagnostic.data)

        controles = {controle["code"]: controle for controle in diagnostic.data["checks"]}
        self.assertTrue(controles["fiche_juridique"]["ok"])
        self.assertTrue(controles["relations_juridiques"]["ok"])

        reponse = self.client.post(
            url,
            {"motif": "Destruction d'une note non juridique après échéance de conservation."},
            format="json",
        )
        self.assertIn(reponse.status_code, (200, 202), reponse.data)
        self.assertFalse(Document.objects.filter(public_id=public_id).exists())
        self.assertTrue(
            FichierPurgeEnAttente.objects.filter(document_public_id=public_id).exists()
        )
        self.assertFalse(TexteJuridique.objects.filter(document_id=document.pk).exists())
        self.assertTrue(
            Notification.objects.filter(
                type=Notification.Type.DOCUMENT_SUPPRIME
            ).exists()
        )
