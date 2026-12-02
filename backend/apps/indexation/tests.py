from datetime import date, timedelta
from decimal import Decimal

from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Service, Utilisateur
from apps.ged.models import Document, MotCle, Version
from apps.juridique.models import TexteJuridique
from apps.referentiels.models import NiveauConfidentialite, TypeDocument, TypeTexte

from .models import ContenuIndexe, TraitementFichier
from .services import (
    recherche_approximative_titre,
    rechercher_contenus,
    rechercher_documents,
    rechercher_par_numero_ou_reference,
    rechercher_textes_juridiques,
)


class BaseIndexation(TestCase):
    def setUp(self):
        self.service = Service.objects.create(code="SJ", libelle="Service juridique", niveau="SERVICE")
        self.user = Utilisateur.objects.create_user("agent", "agent@apmf.local", "pwd123456")
        self.interne = NiveauConfidentialite.objects.get(code="interne")
        self.type_doc = TypeDocument.objects.get(code="note")
        self.type_texte = TypeTexte.objects.get(code="loi")

        self.doc1 = Document.objects.create(
            titre="Contrat de bail commercial",
            reference="BAIL-001",
            description="Analyse juridique d'un bail commercial pour un local",
            type_document=self.type_doc,
            service=self.service,
            proprietaire=self.user,
            niveau_confidentialite=self.interne,
        )
        self.doc2 = Document.objects.create(
            titre="Note sur la fiscalité",
            reference="FISC-001",
            description="Résumé des nouvelles règles fiscales",
            type_document=self.type_doc,
            service=self.service,
            proprietaire=self.user,
            niveau_confidentialite=self.interne,
        )
        self.texte1 = TexteJuridique.objects.create(
            document=self.doc1,
            type_texte=self.type_texte,
            numero="2026-10",
            titre_officiel="Loi de finances rectificative",
            objet="Modification des impôts sur les sociétés",
            date_texte=date(2026, 1, 1),
            source="Journal Officiel",
            reference_publication="REF-001",
            cree_par=self.user,
        )

    def creer_version(self, document, numero=1):
        return Version.objects.create(
            document=document,
            numero=numero,
            fichier_chemin="x",
            nom_original="x.pdf",
            mime="application/pdf",
            taille_octets=1,
            sha256="a" * 64,
            auteur=self.user,
        )

    def vecteur(self, table, pk):
        """Lit la colonne search_vector (absente du modèle Django) sous forme de texte."""
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT search_vector::text FROM {table} WHERE id = %s", [pk])
            return cursor.fetchone()[0]


class IndexationTests(BaseIndexation):
    def test_trigger_mise_a_jour_vector(self):
        vecteur = self.vecteur("ged_document", self.doc1.pk)
        self.assertIsNotNone(vecteur)
        self.assertIn("bail", vecteur.lower())

    def test_trigger_met_a_jour_apres_modification(self):
        Document.objects.filter(pk=self.doc1.pk).update(titre="Règlement du pilotage")
        vecteur = self.vecteur("ged_document", self.doc1.pk)
        self.assertIn("pilotag", vecteur)
        self.assertEqual(rechercher_documents("pilotage").count(), 1)

    def test_vecteur_du_texte_juridique(self):
        vecteur = self.vecteur("juridique_textejuridique", self.texte1.pk)
        self.assertIn("financ", vecteur)

    def test_recherche_plein_texte_document(self):
        results = rechercher_documents("bail")
        self.assertEqual(results.count(), 1)
        self.assertEqual(results.first().pk, self.doc1.pk)

        results_doc = rechercher_documents("fiscal")
        self.assertEqual(results_doc.count(), 1)
        self.assertEqual(results_doc.first().pk, self.doc2.pk)

    def test_recherche_plein_texte_juridique(self):
        results = rechercher_textes_juridiques("finances")
        self.assertEqual(results.count(), 1)
        self.assertEqual(results.first().pk, self.texte1.pk)

    def test_recherche_approximative_trigramme(self):
        results = recherche_approximative_titre("bail comersial")
        self.assertGreaterEqual(results.count(), 1)
        self.assertEqual(results.first().pk, self.doc1.pk)

    def test_recherche_approximative_trop_courte(self):
        self.assertEqual(recherche_approximative_titre("ba").count(), 0)

    def test_recherche_vide(self):
        self.assertEqual(rechercher_documents("").count(), 0)
        self.assertEqual(rechercher_documents("   ").count(), 0)

    def test_recherche_sans_resultat(self):
        self.assertEqual(rechercher_documents("navire").count(), 0)


class RechercheSansAccentsTests(BaseIndexation):
    def test_requete_sans_accent_trouve_texte_accentue(self):
        results = rechercher_documents("fiscalite")
        self.assertEqual([d.pk for d in results], [self.doc2.pk])

    def test_requete_accentuee_et_majuscules(self):
        self.assertEqual(rechercher_documents("FISCALITÉ").count(), 1)

    def test_texte_juridique_sans_accent(self):
        self.assertEqual(rechercher_textes_juridiques("impots societes").count(), 1)

    def test_source_indexee(self):
        self.assertEqual(rechercher_textes_juridiques("journal officiel").count(), 1)

    def test_mots_cles_indexes(self):
        self.doc2.mots_cles.add(MotCle.objects.create(libelle="mouillage"))
        self.assertEqual([d.pk for d in rechercher_documents("mouillage")], [self.doc2.pk])
        self.doc2.mots_cles.clear()
        self.assertEqual(rechercher_documents("mouillage").count(), 0)


class RechercheNumeroTests(BaseIndexation):
    def test_par_fragment_de_numero(self):
        self.assertEqual([t.pk for t in rechercher_par_numero_ou_reference("2026-10")], [self.texte1.pk])

    def test_par_reference_de_publication_insensible_a_la_casse(self):
        self.assertEqual([t.pk for t in rechercher_par_numero_ou_reference("ref-001")], [self.texte1.pk])

    def test_fragment_trop_court(self):
        self.assertEqual(rechercher_par_numero_ou_reference("2").count(), 0)

    def test_numero_inconnu(self):
        self.assertEqual(rechercher_par_numero_ou_reference("9999").count(), 0)


    def test_recherche_numero_respecte_la_limite(self):
        document2 = Document.objects.create(
            titre="Deuxième texte juridique",
            reference="REF-002",
            type_document=TypeDocument.objects.get(code="note"),
            service=self.service,
            proprietaire=self.user,
            niveau_confidentialite=self.interne,
        )

        TexteJuridique.objects.create(
            document=document2,
            type_texte=self.type_texte,
            numero="2026-20",
            titre_officiel="Deuxième texte",
            date_texte=date(2026, 2, 1),
            source="Journal Officiel",
            cree_par=self.user,
        )

        resultats = rechercher_par_numero_ou_reference(
            "2026",
            limit=1,
        )

        self.assertEqual(
            resultats.count(),
            1,
        )
class ContenuIndexeTests(BaseIndexation):
    def test_texte_ocr_indexe_sans_accents(self):
        version = self.creer_version(self.doc1)
        ContenuIndexe.objects.create(
            version=version,
            texte_ocr="Le pilote assure la manœuvre du navire",
            ocr_statut="OK",
            ocr_qualite=Decimal("96.50"),
        )
        self.assertEqual([c.version_id for c in rechercher_contenus("pilote")], [version.pk])
        self.assertEqual([c.version_id for c in rechercher_contenus("manoeuvre")], [version.pk])

    def test_texte_natif_indexe(self):
        version = self.creer_version(self.doc1)
        ContenuIndexe.objects.create(version=version, texte_natif="Conditions de mouillage")
        self.assertEqual(rechercher_contenus("mouillage").count(), 1)

    def test_mise_a_jour_du_texte_reindexe(self):
        version = self.creer_version(self.doc1)
        contenu = ContenuIndexe.objects.create(version=version, texte_natif="ancien contenu")
        ContenuIndexe.objects.filter(pk=contenu.pk).update(texte_natif="nouveau contenu")
        self.assertEqual(rechercher_contenus("ancien").count(), 0)
        self.assertEqual(rechercher_contenus("nouveau").count(), 1)

    def test_date_d_indexation_renseignee(self):
        version = self.creer_version(self.doc1)
        contenu = ContenuIndexe.objects.create(version=version, texte_natif="texte")
        contenu.refresh_from_db()
        self.assertIsNotNone(contenu.indexe_le)

    def test_recherche_contenu_vide(self):
        self.assertEqual(rechercher_contenus("").count(), 0)

    def test_un_seul_contenu_par_version(self):
        version = self.creer_version(self.doc1)
        ContenuIndexe.objects.create(version=version)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ContenuIndexe.objects.create(version=version)

    def test_qualite_ocr_hors_bornes_refusee(self):
        version = self.creer_version(self.doc1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ContenuIndexe.objects.create(version=version, ocr_statut="OK", ocr_qualite=Decimal("120"))

    def test_ocr_reussi_exige_une_qualite(self):
        version = self.creer_version(self.doc1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ContenuIndexe.objects.create(version=version, ocr_statut="OK")


    def test_recherche_contenu_respecte_la_limite(self):
        version1 = self.creer_version(self.doc1)
        version2 = self.creer_version(self.doc2)

        ContenuIndexe.objects.create(
            version=version1,
            texte_natif="texte maritime commun",
        )

        ContenuIndexe.objects.create(
            version=version2,
            texte_natif="texte maritime commun",
        )

        resultats = rechercher_contenus(
            "maritime",
            limit=1,
        )

        self.assertEqual(
            resultats.count(),
            1,
        )
class TraitementFichierTests(BaseIndexation):
    def test_traitement_cree_en_attente(self):
        version = self.creer_version(self.doc1)
        traitement = TraitementFichier.objects.create(version=version, type="OCR")
        self.assertEqual(traitement.statut, "EN_ATTENTE")

    def test_fin_avant_debut_refusee(self):
        version = self.creer_version(self.doc1)
        maintenant = timezone.now()
        with self.assertRaises(IntegrityError), transaction.atomic():
            TraitementFichier.objects.create(
                version=version, type="INDEX", debut=maintenant, fin=maintenant - timedelta(minutes=1)
            )


class IndexTrigrammesTests(TestCase):
    def test_index_presents(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT indexname FROM pg_indexes")
            noms = {ligne[0] for ligne in cursor.fetchall()}
        for attendu in (
            "ged_document_titre_trgm_idx",
            "ged_document_reference_trgm",
            "juridique_texte_numero_trgm",
            "juridique_texte_titre_trgm",
            "juridique_texte_reference_trgm",
            "ged_document_search_vector_idx",
            "juridique_texte_search_vector_idx",
            "contenu_search_vector_gin",
        ):
            self.assertIn(attendu, noms)
