import hashlib
import io
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest import mock

from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings

from apps.accounts import roles, tests_policy
from apps.audit.models import AuditLog

from . import fichiers, services
from .models import Document, Version

PDF = b"%PDF-1.4\n1 0 obj\n<< >>\nendobj\ntrailer\n<< >>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def fabriquer_zip(entrees):
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as archive:
        for nom, contenu in entrees:
            archive.writestr(nom, contenu)
    return tampon.getvalue()


DOCX = fabriquer_zip([("[Content_Types].xml", b"<x/>"), ("word/document.xml", b"<w/>")])
XLSX = fabriquer_zip([("[Content_Types].xml", b"<x/>"), ("xl/workbook.xml", b"<w/>")])
ODT = fabriquer_zip(
    [("mimetype", b"application/vnd.oasis.opendocument.text"), ("content.xml", b"<c/>")]
)


def televerse(nom, contenu):
    return SimpleUploadedFile(nom, contenu)


class StockageTemporaire:
    """Redirige STOCKAGE_ROOT vers un dossier temporaire, supprimé après chaque test."""

    def setUp(self):
        super().setUp()
        temporaire = tempfile.TemporaryDirectory()
        self.addCleanup(temporaire.cleanup)
        surcharge = override_settings(STOCKAGE_ROOT=temporaire.name)
        surcharge.enable()
        self.addCleanup(surcharge.disable)
        self.racine = Path(temporaire.name)

    def fichiers_stockes(self):
        return [p for p in self.racine.rglob("*") if p.is_file()]


class FichiersTests(StockageTemporaire, SimpleTestCase):
    def test_pdf_accepte(self):
        stocke = fichiers.recevoir(televerse("note.pdf", PDF))
        self.assertEqual(stocke.mime, "application/pdf")
        self.assertEqual(stocke.taille, len(PDF))
        self.assertEqual(stocke.sha256, hashlib.sha256(PDF).hexdigest())
        self.assertEqual(fichiers.chemin_absolu(stocke.chemin).read_bytes(), PDF)
        self.assertTrue(stocke.chemin.endswith(".pdf"))
        self.assertNotIn("note", stocke.chemin)

    def test_docx_accepte(self):
        stocke = fichiers.recevoir(televerse("texte.docx", DOCX))
        self.assertTrue(stocke.mime.endswith("wordprocessingml.document"))

    def test_odt_accepte(self):
        stocke = fichiers.recevoir(televerse("texte.odt", ODT))
        self.assertEqual(stocke.mime, "application/vnd.oasis.opendocument.text")

    def test_png_accepte(self):
        self.assertEqual(fichiers.recevoir(televerse("image.PNG", PNG)).mime, "image/png")

    def test_texte_accepte(self):
        stocke = fichiers.recevoir(televerse("lisez-moi.txt", "Bonjour é à\n".encode("utf-8")))
        self.assertEqual(stocke.mime, "text/plain")

    def test_texte_binaire_refuse(self):
        with self.assertRaises(fichiers.FichierRefuse):
            fichiers.recevoir(televerse("faux.txt", b"abc\x00def"))

    def test_extension_interdite(self):
        for nom in ("script.exe", "archive.zip", "page.html", "sans_extension", "ancien.php.txt.exe"):
            with self.subTest(nom=nom):
                with self.assertRaises(fichiers.FichierRefuse):
                    fichiers.recevoir(televerse(nom, PDF))

    def test_contenu_different_de_l_extension(self):
        cas = [
            ("faux.pdf", b"MZ\x90\x00" + b"\x00" * 60),
            ("faux.docx", PDF),
            ("faux.png", PDF),
            ("faux.doc", PDF),
            ("faux.xlsx", DOCX),
            ("faux.odt", DOCX),
        ]
        for nom, contenu in cas:
            with self.subTest(nom=nom):
                with self.assertRaises(fichiers.FichierRefuse):
                    fichiers.recevoir(televerse(nom, contenu))
        self.assertEqual(self.fichiers_stockes(), [])

    def test_fichier_vide(self):
        with self.assertRaises(fichiers.FichierRefuse):
            fichiers.recevoir(televerse("vide.pdf", b""))

    @override_settings(DEPOT_TAILLE_MAX_OCTETS=10)
    def test_taille_maximale(self):
        with self.assertRaises(fichiers.FichierRefuse):
            fichiers.recevoir(televerse("gros.pdf", PDF))
        self.assertEqual(self.fichiers_stockes(), [])

    def test_nom_dangereux_neutralise(self):
        for nom in ("../../evil.pdf", "..\\..\\evil.pdf", "C:\\Windows\\evil.pdf"):
            with self.subTest(nom=nom):
                stocke = fichiers.recevoir(televerse(nom, PDF))
                self.assertEqual(stocke.nom_original, "evil.pdf")
                chemin = fichiers.chemin_absolu(stocke.chemin)
                self.assertIn(self.racine.resolve(), chemin.parents)

    def test_nom_accentue_conserve(self):
        stocke = fichiers.recevoir(televerse("Décret n°2020-15.pdf", PDF))
        self.assertEqual(stocke.nom_original, "Décret n°2020-15.pdf")

    @override_settings(DEPOT_ZIP_MAX_OCTETS=1000)
    def test_archive_trop_volumineuse(self):
        gros = fabriquer_zip(
            [("[Content_Types].xml", b"<x/>"), ("word/document.xml", b"A" * 5000)]
        )
        with self.assertRaises(fichiers.FichierRefuse):
            fichiers.recevoir(televerse("bombe.docx", gros))

    def test_antivirus_detecte_un_fichier_infecte(self):
        commande = [sys.executable, "-c", "import sys; sys.exit(1)"]
        with override_settings(DEPOT_ANTIVIRUS_COMMANDE=commande):
            with self.assertRaises(fichiers.FichierRefuse):
                fichiers.recevoir(televerse("note.pdf", PDF))
        self.assertEqual(self.fichiers_stockes(), [])

    def test_antivirus_sain(self):
        commande = [sys.executable, "-c", "import sys; sys.exit(0)"]
        with override_settings(DEPOT_ANTIVIRUS_COMMANDE=commande):
            stocke = fichiers.recevoir(televerse("note.pdf", PDF))
        self.assertEqual(len(self.fichiers_stockes()), 1)
        self.assertTrue(fichiers.chemin_absolu(stocke.chemin).exists())

    def test_antivirus_indisponible(self):
        with override_settings(DEPOT_ANTIVIRUS_COMMANDE=["commande-introuvable-xyz"]):
            with self.assertRaises(fichiers.FichierRefuse):
                fichiers.recevoir(televerse("note.pdf", PDF))
        self.assertEqual(self.fichiers_stockes(), [])

    def test_supprimer(self):
        stocke = fichiers.recevoir(televerse("note.pdf", PDF))
        fichiers.supprimer(stocke.chemin)
        self.assertEqual(self.fichiers_stockes(), [])
        fichiers.supprimer(stocke.chemin)  # sans erreur si déjà supprimé


class DepotServiceTests(StockageTemporaire, tests_policy.FabriqueTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.service_a = cls.creer_service("SA", "Service A")
        cls.service_b = cls.creer_service("SB", "Service B")
        cls.agent = cls.creer_utilisateur("agent", roles.AGENT_APMF, cls.service_a)
        cls.autre = cls.creer_utilisateur("autre", roles.AGENT_APMF, cls.service_b)
        cls.juriste = cls.creer_utilisateur("juriste", roles.AGENT_JURIDIQUE, cls.service_a)
        cls.admin = cls.creer_utilisateur("admin_sys", roles.ADMIN_SYSTEME)

    def champs(self, **extra):
        base = {
            "titre": "Note de service",
            "type_document": self.type_doc,
            "service": self.service_a,
            "niveau_confidentialite": self.niveaux[2],
        }
        base.update(extra)
        return base

    def evenements(self, document, action):
        return AuditLog.objects.filter(
            objet_type="ged.document", objet_id=str(document.public_id), action=action
        )

    def test_depot_cree_document_version_et_audit(self):
        version = services.deposer_document(
            auteur=self.agent, fichier=televerse("note.pdf", PDF), champs=self.champs()
        )
        document = Document.objects.get(pk=version.document_id)
        self.assertEqual(document.proprietaire, self.agent)
        self.assertEqual(document.version_courante, version)
        self.assertEqual(version.numero, 1)
        self.assertTrue(version.est_original)
        self.assertEqual(version.statut, Version.Statut.BROUILLON)
        self.assertEqual(version.auteur, self.agent)
        self.assertEqual(version.sha256, hashlib.sha256(PDF).hexdigest())
        self.assertTrue(fichiers.chemin_absolu(version.fichier_chemin).exists())
        self.assertEqual(self.evenements(document, AuditLog.Action.CREATION).count(), 1)
        depot = self.evenements(document, AuditLog.Action.DEPOT).get()
        self.assertEqual(depot.nouvelle_valeur["sha256"], version.sha256)
        self.assertEqual(depot.resultat, AuditLog.Resultat.SUCCES)

    def test_ajout_de_version_document_ordinaire(self):
        v1 = services.deposer_document(
            auteur=self.agent, fichier=televerse("note.pdf", PDF), champs=self.champs()
        )
        document = Document.objects.get(pk=v1.document_id)
        v2 = services.ajouter_version(
            document=document,
            fichier=televerse("note-v2.pdf", PDF + b"%v2\n"),
            auteur=self.agent,
            motif="Correction",
        )
        document.refresh_from_db()
        self.assertEqual(v2.numero, 2)
        self.assertFalse(v2.est_original)
        self.assertEqual(v2.motif, "Correction")
        self.assertEqual(document.version_courante, v2)
        self.assertEqual(len(self.fichiers_stockes()), 2)
        self.assertEqual(self.evenements(document, AuditLog.Action.DEPOT).count(), 2)

    def test_ajout_de_version_document_juridique(self):
        v1 = services.deposer_document(
            auteur=self.juriste,
            fichier=televerse("loi.pdf", PDF),
            champs=self.champs(est_juridique=True),
        )
        document = Document.objects.get(pk=v1.document_id)
        v2 = services.ajouter_version(
            document=document,
            fichier=televerse("loi-v2.pdf", PDF + b"%v2\n"),
            auteur=self.juriste,
        )
        document.refresh_from_db()
        self.assertEqual(v2.numero, 2)
        self.assertEqual(document.version_courante, v1)

    def test_ajout_refuse_sans_droit_d_ecriture(self):
        v1 = services.deposer_document(
            auteur=self.agent, fichier=televerse("note.pdf", PDF), champs=self.champs()
        )
        document = Document.objects.get(pk=v1.document_id)
        with self.assertRaises(PermissionDenied):
            services.ajouter_version(
                document=document,
                fichier=televerse("intrus.pdf", PDF + b"%x\n"),
                auteur=self.autre,
            )
        self.assertEqual(document.versions.count(), 1)
        self.assertEqual(len(self.fichiers_stockes()), 1)
        refus = self.evenements(document, AuditLog.Action.REFUS_ACCES).get()
        self.assertEqual(refus.nouvelle_valeur, {"action_demandee": "MODIFIER"})

    def test_depot_refuse_a_l_administrateur(self):
        with self.assertRaises(PermissionDenied):
            services.deposer_document(
                auteur=self.admin, fichier=televerse("note.pdf", PDF), champs=self.champs()
            )
        self.assertEqual(Document.objects.count(), 0)
        self.assertEqual(self.fichiers_stockes(), [])
        refus = AuditLog.objects.get(action=AuditLog.Action.REFUS_ACCES, username_snapshot="admin_sys")
        self.assertEqual(refus.nouvelle_valeur["action_demandee"], "DEPOSER")

    def test_depot_juridique_refuse_a_l_agent(self):
        with self.assertRaises(PermissionDenied):
            services.deposer_document(
                auteur=self.agent,
                fichier=televerse("loi.pdf", PDF),
                champs=self.champs(est_juridique=True),
            )
        self.assertEqual(Document.objects.count(), 0)

    def test_fichier_refuse_journalise(self):
        with self.assertRaises(fichiers.FichierRefuse):
            services.deposer_document(
                auteur=self.agent, fichier=televerse("virus.exe", b"MZ\x90\x00"), champs=self.champs()
            )
        self.assertEqual(Document.objects.count(), 0)
        echec = AuditLog.objects.get(action=AuditLog.Action.DEPOT, username_snapshot="agent")
        self.assertEqual(echec.resultat, AuditLog.Resultat.ECHEC)
        self.assertEqual(echec.nouvelle_valeur["nom"], "virus.exe")
        self.assertIn("Extension", echec.nouvelle_valeur["raison"])

    def test_echec_en_base_supprime_le_fichier(self):
        with mock.patch("apps.ged.services._creer_version", side_effect=RuntimeError("panne")):
            with self.assertRaises(RuntimeError):
                services.deposer_document(
                    auteur=self.agent, fichier=televerse("note.pdf", PDF), champs=self.champs()
                )
        self.assertEqual(Document.objects.count(), 0)
        self.assertEqual(self.fichiers_stockes(), [])
