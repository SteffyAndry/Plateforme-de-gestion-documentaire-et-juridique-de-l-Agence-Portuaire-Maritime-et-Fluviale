from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts import roles, tests_policy
from apps.ged import services
from apps.ged.tests_depot import StockageTemporaire, televerse

from . import ocr, traitement
from .models import ContenuIndexe, TraitementFichier
from .services import rechercher_contenus
from .tests_traitement import pdf_avec_texte


class WorkerOcrTests(StockageTemporaire, tests_policy.FabriqueTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.service = cls.creer_service("SA", "Service A")
        cls.agent = cls.creer_utilisateur("agent", roles.AGENT_APMF, cls.service)

    def deposer_scan(self):
        return services.deposer_document(
            auteur=self.agent,
            fichier=televerse("scan.pdf", pdf_avec_texte("")),
            champs={
                "titre": "Scan",
                "type_document": self.type_doc,
                "service": self.service,
                "niveau_confidentialite": self.niveaux[2],
            },
        )

    def tache_ocr(self, version):
        return TraitementFichier.objects.get(version=version, type=TraitementFichier.Type.OCR)

    def test_reprise_des_taches_bloquees_isolee_par_type(self):
        version = self.deposer_scan()

        tache_indexation = TraitementFichier.objects.get(
            version=version,
            type=TraitementFichier.Type.INDEXATION,
        )
        tache_ocr = TraitementFichier.objects.create(
            version=version,
            type=TraitementFichier.Type.OCR,
        )

        ancien = traitement.timezone.now() - traitement.timedelta(hours=1)

        TraitementFichier.objects.filter(
            pk__in=[tache_indexation.pk, tache_ocr.pk]
        ).update(
            statut=TraitementFichier.Statut.EN_COURS,
            debut=ancien,
            tentatives=1,
        )

        traitement.reprendre_bloques([TraitementFichier.Type.INDEXATION])

        tache_indexation.refresh_from_db()
        tache_ocr.refresh_from_db()

        self.assertEqual(
            tache_indexation.statut,
            TraitementFichier.Statut.EN_ATTENTE,
        )
        self.assertEqual(
            tache_ocr.statut,
            TraitementFichier.Statut.EN_COURS,
        )

        traitement.reprendre_bloques([TraitementFichier.Type.OCR])

        tache_indexation.refresh_from_db()
        tache_ocr.refresh_from_db()

        self.assertEqual(
            tache_indexation.statut,
            TraitementFichier.Statut.EN_ATTENTE,
        )
        self.assertEqual(
            tache_ocr.statut,
            TraitementFichier.Statut.EN_ATTENTE,
        )


    def test_le_worker_d_indexation_ne_prend_pas_l_ocr(self):
        version = self.deposer_scan()
        with mock.patch("apps.indexation.traitement.ocr.disponible", return_value=True):
            self.assertEqual(traitement.traiter_en_attente(), 1)  # indexation seulement
            self.assertEqual(traitement.traiter_en_attente(), 0)  # l'OCR reste en attente
        self.assertEqual(self.tache_ocr(version).statut, TraitementFichier.Statut.EN_ATTENTE)

    def test_le_worker_ocr_traite_les_taches_ocr(self):
        version = self.deposer_scan()
        resultat = ocr.ResultatOcr(
            texte="Decret relatif au port de Toamasina", qualite=88.0, pages=1, moteur="test"
        )
        with mock.patch("apps.indexation.traitement.ocr.disponible", return_value=True), mock.patch(
            "apps.indexation.traitement.ocr.reconnaitre_fichier", return_value=resultat
        ):
            traitement.traiter_en_attente()
            self.assertEqual(traitement.traiter_ocr_en_attente(), 1)
            self.assertEqual(traitement.traiter_ocr_en_attente(), 0)
        contenu = ContenuIndexe.objects.get(version=version)
        self.assertEqual(contenu.ocr_statut, ContenuIndexe.OcrStatut.OK)
        self.assertIn("Toamasina", contenu.texte_ocr)
        self.assertEqual(self.tache_ocr(version).statut, TraitementFichier.Statut.OK)
        self.assertIn(contenu.pk, [c.pk for c in rechercher_contenus("Toamasina")])

    def test_sans_tesseract_rien_n_est_traite(self):
        version = self.deposer_scan()
        traitement.traiter_en_attente()
        with mock.patch("apps.indexation.traitement.ocr.disponible", return_value=False):
            self.assertEqual(traitement.traiter_ocr_en_attente(), 0)
        self.assertEqual(self.tache_ocr(version).statut, TraitementFichier.Statut.EN_ATTENTE)

    def test_commande_sans_tesseract(self):
        with mock.patch("apps.indexation.ocr.disponible", return_value=False):
            with self.assertRaises(CommandError):
                call_command("traiter_ocr")
