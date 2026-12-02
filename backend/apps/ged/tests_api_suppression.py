import uuid
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import roles
from apps.audit.models import AuditLog
from apps.ged import fichiers
from apps.ged.models import Document, FichierPurgeEnAttente, Version
from apps.juridique.models import TexteJuridique
from apps.notifications.models import Notification
from apps.referentiels.models import RegleConservation
from apps.workflow.tests_circuit import BaseCircuit


class SuppressionDefinitiveAPITests(BaseCircuit):
    """Tests HTTP de l'endpoint de suppression definitive."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.admin_purge = cls.creer_utilisateur(
            "admin_purge_api",
            roles.ADMIN_SYSTEME,
        )

    def setUp(self):
        super().setUp()
        self.client = APIClient()

    def url_suppression(self, public_id):
        return (
            f"/api/documents/{public_id}/"
            "suppression-definitive/"
        )

    def creer_document_eligible(self):
        document = self.deposer_texte(
            titre=f"Document API purge {uuid.uuid4().hex}"
        )
        self.creer_fiche(document)

        regle = RegleConservation.objects.create(
            code="purge_api_test",
            libelle="Regle de destruction pour test API",
            description="Regle reservee aux tests automatises.",
            actif=True,
            duree_mois=120,
            sort_final=RegleConservation.SortFinal.DESTRUCTION,
        )

        Document.objects.filter(pk=document.pk).update(
            regle_conservation=regle,
            conservation_jusqua=timezone.localdate() - timedelta(days=1),
        )

        return Document.objects.get(pk=document.pk)

    def poster(self, document, motif="Decision juridique de destruction."):
        return self.client.post(
            self.url_suppression(document.public_id),
            {"motif": motif},
            format="json",
        )

    def verifier_refus_audite(self, utilisateur, public_id):
        evenement = AuditLog.objects.get(
            action=AuditLog.Action.REFUS_ACCES,
            objet_type="ged.document",
            objet_id=str(public_id),
            username_snapshot=utilisateur.username,
        )
        self.assertEqual(
            evenement.nouvelle_valeur["action_demandee"],
            "SUPPRESSION_DEFINITIVE",
        )

    def test_agent_apmf_refuse_et_tentative_journalisee(self):
        document = self.creer_document_eligible()
        public_id = document.public_id

        self.client.force_authenticate(self.agent)
        reponse = self.poster(document)

        self.assertEqual(reponse.status_code, 403, reponse.data)
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())
        self.assertEqual(FichierPurgeEnAttente.objects.count(), 0)
        self.verifier_refus_audite(self.agent, public_id)

    def test_agent_juridique_refuse_et_tentative_journalisee(self):
        document = self.creer_document_eligible()
        public_id = document.public_id

        self.client.force_authenticate(self.juriste)
        reponse = self.poster(document)

        self.assertEqual(reponse.status_code, 403, reponse.data)
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())
        self.verifier_refus_audite(self.juriste, public_id)

    def test_administrateur_systeme_refuse_et_tentative_journalisee(self):
        document = self.creer_document_eligible()
        public_id = document.public_id

        self.client.force_authenticate(self.admin_purge)
        reponse = self.poster(document)

        self.assertEqual(reponse.status_code, 403, reponse.data)
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())
        self.verifier_refus_audite(self.admin_purge, public_id)

    def test_utilisateur_anonyme_refuse(self):
        document = self.creer_document_eligible()

        self.client.force_authenticate(None)
        reponse = self.poster(document)

        self.assertIn(reponse.status_code, (401, 403))
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())

    def test_motif_absent_ou_vide_refuse(self):
        document = self.creer_document_eligible()
        self.client.force_authenticate(self.responsable)

        sans_motif = self.client.post(
            self.url_suppression(document.public_id),
            {},
            format="json",
        )
        self.assertEqual(sans_motif.status_code, 400, sans_motif.data)

        motif_vide = self.client.post(
            self.url_suppression(document.public_id),
            {"motif": "     "},
            format="json",
        )
        self.assertEqual(motif_vide.status_code, 400, motif_vide.data)

        self.assertTrue(Document.objects.filter(pk=document.pk).exists())
        self.assertEqual(FichierPurgeEnAttente.objects.count(), 0)

    def test_motif_superieur_a_2000_caracteres_refuse(self):
        document = self.creer_document_eligible()
        self.client.force_authenticate(self.responsable)

        reponse = self.poster(document, motif="A" * 2001)

        self.assertEqual(reponse.status_code, 400, reponse.data)
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())

    def test_publication_active_refuse_sans_suppression(self):
        document = self.texte_publie()
        public_id = document.public_id

        self.client.force_authenticate(self.responsable)
        reponse = self.poster(document)

        self.assertEqual(reponse.status_code, 409, reponse.data)
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())
        self.assertEqual(FichierPurgeEnAttente.objects.count(), 0)

    def test_document_inexistant_retourne_404(self):
        self.client.force_authenticate(self.responsable)

        reponse = self.client.post(
            self.url_suppression(uuid.uuid4()),
            {"motif": "Motif de test."},
            format="json",
        )

        self.assertEqual(reponse.status_code, 404)

    def test_responsable_juridique_peut_supprimer_definitivement(self):
        document = self.creer_document_eligible()
        public_id = document.public_id

        texte = TexteJuridique.objects.get(document=document)
        titre_notification = texte.titre_officiel

        version = Version.objects.get(document=document)
        chemin_physique = fichiers.chemin_absolu(version.fichier_chemin)

        self.assertTrue(chemin_physique.is_file())

        self.client.force_authenticate(self.responsable)
        motif = "Decision juridique de destruction apres echeance."
        reponse = self.poster(document, motif=motif)

        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertFalse(Document.objects.filter(pk=document.pk).exists())
        self.assertFalse(Version.objects.filter(pk=version.pk).exists())

        # Le fichier physique reste present jusqu'au nettoyeur.
        self.assertTrue(chemin_physique.is_file())

        entree = FichierPurgeEnAttente.objects.get(
            document_public_id=public_id,
            chemin=version.fichier_chemin,
        )
        self.assertEqual(entree.sha256, version.sha256)

        # L'audit conserve l'identite publique et le motif.
        evenement = AuditLog.objects.get(
            action=AuditLog.Action.SUPPRESSION_DEFINITIVE,
            objet_type="ged.document",
            objet_id=str(public_id),
        )
        self.assertEqual(evenement.nouvelle_valeur["motif"], motif)

        # La notification de suppression ne conserve aucun lien vers le document.
        notification = Notification.objects.filter(
            type=Notification.Type.DOCUMENT_SUPPRIME,
            message__contains=titre_notification,
        ).first()

        self.assertIsNotNone(notification)
        self.assertEqual(notification.objet_type, "")
        self.assertEqual(notification.objet_id, "")
    def test_diagnostic_get_utilisateur_anonyme_refuse(self):
        document = self.deposer_texte("Diagnostic anonyme")
        self.creer_fiche(document)

        self.client.force_authenticate(None)
        reponse = self.client.get(self.url_suppression(document.public_id))

        self.assertIn(reponse.status_code, (401, 403))
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())

    def test_diagnostic_get_agent_refuse(self):
        document = self.deposer_texte("Diagnostic agent")
        self.creer_fiche(document)

        self.client.force_authenticate(self.agent)
        reponse = self.client.get(self.url_suppression(document.public_id))

        self.assertEqual(reponse.status_code, 403, reponse.data)
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())

    def test_diagnostic_get_publication_active_explique_le_blocage(self):
        document = self.texte_publie()

        self.client.force_authenticate(self.responsable)
        reponse = self.client.get(self.url_suppression(document.public_id))

        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertFalse(reponse.data["eligible"])

        controles = {
            controle["code"]: controle
            for controle in reponse.data["checks"]
        }

        self.assertIn("publications", controles)
        self.assertFalse(controles["publications"]["ok"])
        self.assertIn("active", controles["publications"]["detail"].lower())
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())

    def test_diagnostic_get_document_eligible(self):
        document = self.creer_document_eligible()
        version = Version.objects.get(document=document)
        chemin = fichiers.chemin_absolu(version.fichier_chemin)

        self.assertTrue(chemin.is_file())

        self.client.force_authenticate(self.responsable)
        reponse = self.client.get(self.url_suppression(document.public_id))

        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertTrue(reponse.data["eligible"], reponse.data)

        controles = {
            controle["code"]: controle
            for controle in reponse.data["checks"]
        }

        self.assertIn("publications", controles)
        self.assertTrue(controles["publications"]["ok"])
        self.assertIn("relations_juridiques", controles)
        self.assertTrue(controles["relations_juridiques"]["ok"])
        self.assertIn("fichiers", controles)
        self.assertTrue(controles["fichiers"]["ok"])
        self.assertIn("partage", controles)
        self.assertIn("file_purge", controles)

        # La regle et l'echeance ne constituent plus des controles bloquants.
        self.assertNotIn("regle", controles)
        self.assertNotIn("echeance", controles)

        for controle in reponse.data["checks"]:
            self.assertIn("action_recommandee", controle)
            self.assertIn("intervention_requise", controle)
            self.assertTrue(controle["action_recommandee"])
            self.assertTrue(controle["intervention_requise"])

        self.assertTrue(Document.objects.filter(pk=document.pk).exists())
        self.assertTrue(Version.objects.filter(pk=version.pk).exists())
        self.assertTrue(chemin.is_file())
        self.assertEqual(FichierPurgeEnAttente.objects.count(), 0)
