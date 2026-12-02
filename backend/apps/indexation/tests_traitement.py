import io
import zipfile
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase

from apps.accounts import roles, tests_policy
from apps.ged import services
from apps.ged.tests_depot import DOCX, ODT, PNG, StockageTemporaire, fabriquer_zip, televerse
from apps.ged import fichiers

from . import extraction, traitement
from .models import ContenuIndexe, TraitementFichier
from .services import rechercher_contenus


def pdf_avec_texte(texte):
    flux = f"BT /F1 12 Tf 72 720 Td ({texte}) Tj ET".encode()
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(flux) + flux + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    sortie = bytearray(b"%PDF-1.4\n")
    positions = []
    for numero, objet in enumerate(objets, 1):
        positions.append(len(sortie))
        sortie += f"{numero} 0 obj\n".encode() + objet + b"\nendobj\n"
    xref = len(sortie)
    sortie += f"xref\n0 {len(objets) + 1}\n".encode() + b"0000000000 65535 f \n"
    for position in positions:
        sortie += f"{position:010d} 00000 n \n".encode()
    sortie += (
        f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(sortie)


class ExtractionTests(SimpleTestCase):
    def setUp(self):
        temporaire = tempfile.TemporaryDirectory()
        self.addCleanup(temporaire.cleanup)
        self.dossier = Path(temporaire.name)

    def ecrire(self, nom, contenu):
        chemin = self.dossier / nom
        chemin.write_bytes(contenu)
        return chemin

    def test_docx(self):
        contenu = fabriquer_zip(
            [
                (
                    "word/document.xml",
                    "<w:document><w:body><w:p><w:r><w:t>Article premier</w:t></w:r></w:p>"
                    "<w:p><w:r><w:t>Le r&#232;glement &amp; la loi</w:t></w:r></w:p>"
                    "</w:body></w:document>",
                )
            ]
        )
        texte = extraction.extraire_texte(self.ecrire("a.docx", contenu), ".docx")
        self.assertEqual(texte, "Article premier\nLe règlement & la loi")

    def test_odt(self):
        contenu = fabriquer_zip(
            [
                ("mimetype", b"application/vnd.oasis.opendocument.text"),
                ("content.xml", "<office:text><text:p>Convention portuaire</text:p></office:text>"),
            ]
        )
        self.assertEqual(
            extraction.extraire_texte(self.ecrire("a.odt", contenu), ".odt"),
            "Convention portuaire",
        )

    def test_xlsx(self):
        contenu = fabriquer_zip(
            [("xl/sharedStrings.xml", "<sst><si><t>Budget</t></si><si><t>2026</t></si></sst>")]
        )
        self.assertEqual(
            extraction.extraire_texte(self.ecrire("a.xlsx", contenu), ".xlsx"), "Budget\n2026"
        )

    def test_pptx_dans_l_ordre_des_diapositives(self):
        contenu = fabriquer_zip(
            [
                ("ppt/slides/slide2.xml", "<p><a:p><a:t>Deux</a:t></a:p></p>"),
                ("ppt/slides/slide1.xml", "<p><a:p><a:t>Un</a:t></a:p></p>"),
            ]
        )
        self.assertEqual(
            extraction.extraire_texte(self.ecrire("a.pptx", contenu), ".pptx"), "Un\nDeux"
        )

    def test_texte_ancien_encodage(self):
        contenu = "Café à Madagascar".encode("cp1252")
        self.assertEqual(
            extraction.extraire_texte(self.ecrire("a.txt", contenu), ".txt"), "Café à Madagascar"
        )

    def test_pdf_avec_texte(self):
        chemin = self.ecrire("a.pdf", pdf_avec_texte("Decret relatif au port de Toamasina"))
        texte = extraction.extraire_texte(chemin, ".pdf")
        self.assertIn("Toamasina", texte)
        self.assertFalse(extraction.necessite_ocr(".pdf", texte))

    def test_pdf_numerise_necessite_l_ocr(self):
        chemin = self.ecrire("a.pdf", pdf_avec_texte(""))
        texte = extraction.extraire_texte(chemin, ".pdf")
        self.assertEqual(texte.strip(), "")
        self.assertTrue(extraction.necessite_ocr(".pdf", texte))

    def test_image_necessite_l_ocr(self):
        self.assertEqual(extraction.extraire_texte(self.ecrire("a.png", PNG), ".png"), "")
        self.assertTrue(extraction.necessite_ocr(".png", ""))

    def test_fichiers_illisibles(self):
        cas = [(".pdf", b"%PDF-1.4 garbage"), (".docx", b"pas une archive"), (".xlsx", b"PK\x03\x04x")]
        for extension, contenu in cas:
            with self.subTest(extension=extension):
                with self.assertRaises(extraction.ExtractionImpossible):
                    extraction.extraire_texte(self.ecrire("x" + extension, contenu), extension)


class TraitementTests(StockageTemporaire, tests_policy.FabriqueTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.service = cls.creer_service("SA", "Service A")
        cls.agent = cls.creer_utilisateur("agent", roles.AGENT_APMF, cls.service)

    def deposer(self, nom, contenu):
        return services.deposer_document(
            auteur=self.agent,
            fichier=televerse(nom, contenu),
            champs={
                "titre": nom,
                "type_document": self.type_doc,
                "service": self.service,
                "niveau_confidentialite": self.niveaux[2],
            },
        )

    def tache(self, version, type_=TraitementFichier.Type.INDEXATION):
        return TraitementFichier.objects.get(version=version, type=type_)

    def test_pdf_avec_texte_indexe(self):
        version = self.deposer("decret.pdf", pdf_avec_texte("Decret relatif au port de Toamasina"))
        self.assertEqual(self.tache(version).statut, TraitementFichier.Statut.EN_ATTENTE)
        self.assertFalse(ContenuIndexe.objects.filter(version=version).exists())

        self.assertEqual(traitement.traiter_en_attente(), 1)

        tache = self.tache(version)
        self.assertEqual(tache.statut, TraitementFichier.Statut.OK)
        self.assertEqual(tache.tentatives, 1)
        contenu = ContenuIndexe.objects.get(version=version)
        self.assertIn("Toamasina", contenu.texte_natif)
        self.assertEqual(contenu.ocr_statut, ContenuIndexe.OcrStatut.NON_APPLICABLE)
        self.assertIsNotNone(contenu.indexe_le)
        self.assertFalse(
            TraitementFichier.objects.filter(
                version=version, type=TraitementFichier.Type.OCR
            ).exists()
        )

    def test_la_recherche_plein_texte_trouve_le_contenu(self):
        version = self.deposer("decret.pdf", pdf_avec_texte("Decret relatif au port de Toamasina"))
        traitement.traiter_en_attente()
        contenu = ContenuIndexe.objects.get(version=version)
        self.assertIn(contenu.pk, [c.pk for c in rechercher_contenus("Toamasina")])

    def test_pdf_numerise_reste_en_attente_d_ocr(self):
        version = self.deposer("scan.pdf", pdf_avec_texte(""))
        traitement.traiter_en_attente()
        contenu = ContenuIndexe.objects.get(version=version)
        self.assertEqual(contenu.ocr_statut, ContenuIndexe.OcrStatut.EN_ATTENTE)
        self.assertEqual(contenu.texte_ocr, "")
        self.assertIsNone(contenu.ocr_qualite)
        ocr = self.tache(version, TraitementFichier.Type.OCR)
        self.assertEqual(ocr.statut, TraitementFichier.Statut.EN_ATTENTE)
        # Le worker d'indexation ne touche pas à l'OCR et n'en crée pas un second.
        self.assertEqual(traitement.traiter_en_attente(), 0)
        self.assertEqual(
            TraitementFichier.objects.filter(version=version, type=TraitementFichier.Type.OCR).count(),
            1,
        )

    def test_image_en_attente_d_ocr(self):
        version = self.deposer("photo.png", PNG)
        traitement.traiter_en_attente()
        contenu = ContenuIndexe.objects.get(version=version)
        self.assertEqual(contenu.ocr_statut, ContenuIndexe.OcrStatut.EN_ATTENTE)
        self.assertTrue(
            TraitementFichier.objects.filter(
                version=version, type=TraitementFichier.Type.OCR
            ).exists()
        )

    def test_fichier_absent_echec_definitif(self):
        version = self.deposer("decret.pdf", pdf_avec_texte("Texte"))
        fichiers.supprimer(version.fichier_chemin)
        traitement.traiter_en_attente()
        tache = self.tache(version)
        self.assertEqual(tache.statut, TraitementFichier.Statut.ECHEC)
        self.assertEqual(tache.tentatives, 1)
        self.assertNotEqual(tache.erreur, "")

    def test_erreur_temporaire_reessayee_puis_echec(self):
        version = self.deposer("decret.pdf", pdf_avec_texte("Texte"))
        with mock.patch("apps.indexation.traitement._indexer", side_effect=RuntimeError("panne")):
            traitement.traiter_en_attente()
            tache = self.tache(version)
            self.assertEqual(tache.statut, TraitementFichier.Statut.EN_ATTENTE)
            self.assertEqual(tache.tentatives, 1)
            self.assertIn("panne", tache.erreur)
            traitement.traiter_en_attente()
            traitement.traiter_en_attente()
        tache = self.tache(version)
        self.assertEqual(tache.statut, TraitementFichier.Statut.ECHEC)
        self.assertEqual(tache.tentatives, traitement.TENTATIVES_MAX)

    def test_reprendre_les_traitements_bloques(self):
        v1 = self.deposer("a.pdf", pdf_avec_texte("Un"))
        v2 = self.deposer("b.pdf", pdf_avec_texte("Deux"))
        ancien = traitement.timezone.now() - traitement.timedelta(hours=1)
        TraitementFichier.objects.filter(version=v1).update(
            statut=TraitementFichier.Statut.EN_COURS, debut=ancien, tentatives=1
        )
        TraitementFichier.objects.filter(version=v2).update(
            statut=TraitementFichier.Statut.EN_COURS,
            debut=ancien,
            tentatives=traitement.TENTATIVES_MAX,
        )
        traitement.reprendre_bloques()
        self.assertEqual(self.tache(v1).statut, TraitementFichier.Statut.EN_ATTENTE)
        self.assertEqual(self.tache(v2).statut, TraitementFichier.Statut.ECHEC)

    def test_commande_traiter_fichiers(self):
        version = self.deposer("decret.pdf", pdf_avec_texte("Texte"))
        sortie = StringIO()
        call_command("traiter_fichiers", stdout=sortie)
        self.assertIn("Traités : 1", sortie.getvalue())
        self.assertEqual(self.tache(version).statut, TraitementFichier.Statut.OK)

    def test_reindexation_conserve_un_ocr_reussi(self):
        version = self.deposer("decret.pdf", pdf_avec_texte("Texte"))
        traitement.traiter_en_attente()
        ContenuIndexe.objects.filter(version=version).update(
            ocr_statut=ContenuIndexe.OcrStatut.OK, ocr_qualite=90
        )
        traitement.planifier_indexation(version)
        self.assertEqual(traitement.traiter_en_attente(), 1)
        contenu = ContenuIndexe.objects.get(version=version)
        self.assertEqual(contenu.ocr_statut, ContenuIndexe.OcrStatut.OK)
