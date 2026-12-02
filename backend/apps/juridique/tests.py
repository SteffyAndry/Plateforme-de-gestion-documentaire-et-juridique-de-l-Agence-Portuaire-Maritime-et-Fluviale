from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Service, Utilisateur
from apps.ged.models import Document, Version
from apps.referentiels.models import (
    NiveauConfidentialite,
    StatutJuridique,
    TypeDocument,
    TypeRelation,
    TypeTexte,
)

from .models import RelationJuridique, StatutHistorique, TexteJuridique


class BaseJuridique(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.service = Service.objects.create(code="SJ", libelle="Service juridique", niveau="SERVICE")
        cls.user = Utilisateur.objects.create_user("juriste", "juriste@apmf.local", "motdepasse-long-1")
        cls.resp = Utilisateur.objects.create_user("resp", "resp@apmf.local", "motdepasse-long-2")
        cls.arrete = TypeTexte.objects.get(code="arrete")

    def creer_texte(self, numero="2026-041", **extra):
        document = Document.objects.create(
            titre=f"Arrêté {numero}",
            type_document=TypeDocument.objects.get(code="texte_juridique"),
            service=self.service,
            proprietaire=self.user,
            niveau_confidentialite=NiveauConfidentialite.objects.get(code="public"),
            est_juridique=True,
        )
        valeurs = dict(
            document=document,
            type_texte=self.arrete,
            numero=numero,
            titre_officiel=f"Arrêté n° {numero}",
            cree_par=self.user,
        )
        valeurs.update(extra)
        return TexteJuridique.objects.create(**valeurs)

    def historique(self, texte, debut, fin=None, valide=True, code="en_vigueur"):
        return StatutHistorique.objects.create(
            texte=texte,
            statut=StatutJuridique.objects.get(code=code),
            date_effet_debut=debut,
            date_effet_fin=fin,
            propose_par=self.user,
            valide_par=self.resp if valide else None,
            date_validation=timezone.now() if valide else None,
        )


class TexteTests(BaseJuridique):
    def test_statut_par_defaut_non_verifie(self):
        self.assertEqual(self.creer_texte().statut.code, "non_verifie")

    def test_annee_deduite_de_la_date(self):
        texte = self.creer_texte(date_texte=date(2026, 9, 24))
        self.assertEqual(texte.annee, 2026)

    def test_un_seul_texte_par_document(self):
        texte = self.creer_texte()
        with self.assertRaises(IntegrityError), transaction.atomic():
            TexteJuridique.objects.create(
                document=texte.document,
                type_texte=self.arrete,
                numero="autre",
                titre_officiel="x",
                cree_par=self.user,
            )

    def test_version_d_un_autre_document_refusee(self):
        texte = self.creer_texte("A")
        autre = self.creer_texte("B")
        version = Version.objects.create(
            document=autre.document,
            numero=1,
            fichier_chemin="x",
            nom_original="x.pdf",
            mime="application/pdf",
            taille_octets=1,
            sha256="a" * 64,
            auteur=self.user,
        )
        texte.version_originale = version
        with self.assertRaises(ValidationError):
            texte.full_clean(exclude=["public_id"])


class StatutHistoriqueTests(BaseJuridique):
    def test_fin_avant_debut_refusee(self):
        texte = self.creer_texte()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.historique(texte, date(2026, 5, 1), date(2026, 4, 1))

    def test_validation_incomplete_refusee(self):
        texte = self.creer_texte()
        with self.assertRaises(IntegrityError), transaction.atomic():
            StatutHistorique.objects.create(
                texte=texte,
                statut=StatutJuridique.objects.get(code="en_vigueur"),
                date_effet_debut=date(2026, 1, 1),
                valide_par=self.resp,
            )

    def test_periodes_consecutives_autorisees(self):
        texte = self.creer_texte()
        self.historique(texte, date(2026, 1, 1), date(2026, 1, 31), code="publie")
        self.historique(texte, date(2026, 2, 1), None, code="en_vigueur")
        self.assertEqual(texte.historique_statuts.count(), 2)

    def test_chevauchement_valide_refuse(self):
        texte = self.creer_texte()
        self.historique(texte, date(2026, 1, 1), date(2026, 3, 31))
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.historique(texte, date(2026, 3, 1), date(2026, 6, 30), code="modifie")

    def test_periode_ouverte_chevauchante_refusee(self):
        texte = self.creer_texte()
        self.historique(texte, date(2026, 1, 1), None)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.historique(texte, date(2027, 1, 1), None, code="abroge")

    def test_proposition_non_validee_peut_chevaucher(self):
        texte = self.creer_texte()
        self.historique(texte, date(2026, 1, 1), None)
        self.historique(texte, date(2026, 6, 1), None, valide=False, code="abroge")
        self.assertEqual(texte.historique_statuts.count(), 2)

    def test_autre_texte_non_concerne(self):
        a, b = self.creer_texte("A"), self.creer_texte("B")
        self.historique(a, date(2026, 1, 1), None)
        self.historique(b, date(2026, 1, 1), None)
        self.assertEqual(StatutHistorique.objects.count(), 2)


    def test_validation_complete_conserve_le_validateur_et_la_date(self):
        texte = self.creer_texte()

        historique = self.historique(
            texte,
            date(2026, 1, 1),
            None,
            valide=True,
        )

        historique.refresh_from_db()

        self.assertEqual(
            historique.valide_par_id,
            self.resp.pk,
        )

        self.assertIsNotNone(
            historique.date_validation,
        )
class RelationTests(BaseJuridique):

    def test_relation_validee_conserve_le_validateur(self):
        a, b = self.creer_texte("A"), self.creer_texte("B")

        relation = self.creer_relation(
            a,
            b,
            valide_par=self.resp,
            date_validation=timezone.now(),
        )

        relation.refresh_from_db()

        self.assertEqual(
            relation.valide_par_id,
            self.resp.pk,
        )

        self.assertIsNotNone(
            relation.date_validation,
        )


    def creer_relation(self, source, cible, code="modifie", **extra):
        valeurs = dict(
            texte_source=source,
            texte_cible=cible,
            type_relation=TypeRelation.objects.get(code=code),
            cree_par=self.user,
        )
        valeurs.update(extra)
        return RelationJuridique.objects.create(**valeurs)

    def test_relation_valide(self):
        a, b = self.creer_texte("A"), self.creer_texte("B")
        relation = self.creer_relation(a, b)
        self.assertEqual(relation.type_relation.inverse.code, "est_modifie_par")
        self.assertEqual(b.relations_entrantes.count(), 1)

    def test_source_egale_cible_refusee(self):
        a = self.creer_texte("A")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.creer_relation(a, a)

    def test_doublon_refuse(self):
        a, b = self.creer_texte("A"), self.creer_texte("B")
        self.creer_relation(a, b)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.creer_relation(a, b)

    def test_meme_couple_autre_type_autorise(self):
        a, b = self.creer_texte("A"), self.creer_texte("B")
        self.creer_relation(a, b, "modifie")
        self.creer_relation(a, b, "cite")
        self.assertEqual(a.relations_sortantes.count(), 2)

    def test_sens_inverse_refuse_par_la_validation(self):
        a, b = self.creer_texte("A"), self.creer_texte("B")
        relation = RelationJuridique(
            texte_source=a,
            texte_cible=b,
            type_relation=TypeRelation.objects.get(code="est_modifie_par"),
            cree_par=self.user,
        )
        with self.assertRaises(ValidationError):
            relation.full_clean()

    def test_validation_incomplete_refusee(self):
        a, b = self.creer_texte("A"), self.creer_texte("B")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.creer_relation(a, b, valide_par=self.resp)
