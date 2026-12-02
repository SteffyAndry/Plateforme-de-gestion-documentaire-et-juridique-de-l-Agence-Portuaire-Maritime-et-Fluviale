
import uuid

from rest_framework.test import APIClient

from apps.accounts import roles
from apps.audit.models import AuditLog
from apps.referentiels.models import RegleConservation
from apps.workflow.tests_circuit import BaseCircuit
from apps.accounts.models import Service
from apps.ged.models import Dossier


class GestionConservationDocumentAPITests(BaseCircuit):
    """Tests des droits de gestion des métadonnées de conservation."""

    DATE_CONSERVATION = "2035-12-31"



    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.regle_test = RegleConservation.objects.create(
            code="api_conservation_patch_test",
            libelle="Règle de conservation de test API",
            description="Règle réservée aux tests automatisés.",
            actif=True,
            duree_mois=120,
            sort_final=RegleConservation.SortFinal.DESTRUCTION,
        )

    def setUp(self):
        super().setUp()
        self.client = APIClient()

    def url_document(self, document):
        return f"/api/documents/{document.public_id}/"

    def creer_document_dans_etat(self, etat, index):
        document = self.deposer_texte(
            titre=f"Document conservation {etat} {uuid.uuid4().hex}"
        )

        self.creer_fiche(
            document,
            numero=f"2026-{900 + index}",
        )

        self.avancer(document, "preparer", "soumettre", "verifier")

        if etat in ("PUBLIE", "RETIRE"):
            self.agir("valider", document, self.responsable)
            self.agir("publier", document, self.responsable)

        if etat == "RETIRE":
            self.agir(
                "retirer",
                document,
                self.responsable,
                "Retrait pour test de conservation",
            )

        return document

    def test_responsable_modifie_conservation_sur_validation_publication_et_retrait(
        self,
    ):
        self.client.force_authenticate(self.responsable)

        etats = ("VALIDATION", "PUBLIE", "RETIRE")

        for index, etat in enumerate(etats, start=1):
            with self.subTest(etat=etat):
                document = self.creer_document_dans_etat(etat, index)

                reponse = self.client.patch(
                    self.url_document(document),
                    {
                        "regle_conservation": self.regle_test.code,
                        "conservation_jusqua": self.DATE_CONSERVATION,
                    },
                    format="json",
                )

                self.assertEqual(
                    reponse.status_code,
                    200,
                    getattr(reponse, "data", None),
                )

                document.refresh_from_db()

                self.assertEqual(
                    document.regle_conservation_id,
                    self.regle_test.pk,
                )
                self.assertEqual(
                    document.conservation_jusqua.isoformat(),
                    self.DATE_CONSERVATION,
                )

                self.assertTrue(
                    AuditLog.objects.filter(
                        action=AuditLog.Action.MODIFICATION_METADONNEES,
                        objet_id=str(document.public_id),
                        utilisateur=self.responsable,
                    ).exists()
                )

    def test_agent_juridique_ne_beneficie_pas_de_l_exception(self):
        document = self.creer_document_dans_etat("PUBLIE", 10)

        self.client.force_authenticate(self.juriste)

        reponse = self.client.patch(
            self.url_document(document),
            {"conservation_jusqua": self.DATE_CONSERVATION},
            format="json",
        )

        self.assertEqual(reponse.status_code, 403)

        document.refresh_from_db()

        self.assertIsNone(document.conservation_jusqua)
        self.assertIsNone(document.regle_conservation_id)

    def test_agent_juridique_ne_peut_pas_rattacher_dossier_sur_document_publie(self):
        document = self.creer_document_dans_etat("PUBLIE", 12)

        dossier = Dossier.objects.create(
            nom=f"Dossier refus agent {uuid.uuid4().hex}",
            service=document.service,
            niveau_confidentialite=document.niveau_confidentialite,
            proprietaire=self.responsable,
        )

        self.client.force_authenticate(self.juriste)

        reponse = self.client.patch(
            self.url_document(document),
            {"dossier": str(dossier.public_id)},
            format="json",
        )

        self.assertEqual(reponse.status_code, 403)

        document.refresh_from_db()
        self.assertIsNone(document.dossier_id)

    def test_responsable_ne_peut_pas_rattacher_dossier_autre_service(self):
        document = self.creer_document_dans_etat("PUBLIE", 13)

        service_externe = Service.objects.create(
            code=f"EXT{uuid.uuid4().hex[:8]}",
            libelle="Service externe de test",
            niveau=Service.Niveau.SERVICE,
        )

        dossier = Dossier.objects.create(
            nom=f"Dossier externe {uuid.uuid4().hex}",
            service=service_externe,
            niveau_confidentialite=document.niveau_confidentialite,
            proprietaire=self.responsable,
        )

        self.client.force_authenticate(self.responsable)

        reponse = self.client.patch(
            self.url_document(document),
            {"dossier": str(dossier.public_id)},
            format="json",
        )

        self.assertEqual(reponse.status_code, 400, reponse.data)

        document.refresh_from_db()
        self.assertIsNone(document.dossier_id)
