from datetime import timedelta

from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Service, Utilisateur
from apps.referentiels.models import NiveauConfidentialite, TypeDocument

from .models import Document, Dossier, DroitAcces, Version

SHA = "a" * 64


class BaseGed(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.service = Service.objects.create(code="SJ", libelle="Service juridique", niveau="SERVICE")
        cls.user = Utilisateur.objects.create_user("agent", "agent@apmf.local", "motdepasse-long-1")
        cls.interne = NiveauConfidentialite.objects.get(code="interne")
        cls.type_doc = TypeDocument.objects.get(code="note")

    def creer_document(self, titre="Note 1"):
        return Document.objects.create(
            titre=titre,
            type_document=self.type_doc,
            service=self.service,
            proprietaire=self.user,
            niveau_confidentialite=self.interne,
        )

    def creer_version(self, document, numero=1, **extra):
        valeurs = dict(
            document=document,
            numero=numero,
            fichier_chemin="originals/2026/10/x",
            nom_original="x.pdf",
            mime="application/pdf",
            taille_octets=10,
            sha256=SHA,
            auteur=self.user,
        )
        valeurs.update(extra)
        return Version.objects.create(**valeurs)


class DossierTests(BaseGed):
    def creer_dossier(self, nom, parent=None):
        return Dossier.objects.create(
            nom=nom,
            parent=parent,
            service=self.service,
            niveau_confidentialite=self.interne,
            proprietaire=self.user,
        )

    def test_chemin_calcule(self):
        racine = self.creer_dossier("Racine")
        enfant = self.creer_dossier("Enfant", racine)
        self.assertEqual(racine.chemin, f"/{racine.pk}/")
        self.assertEqual(enfant.chemin, f"/{racine.pk}/{enfant.pk}/")

    def test_nom_unique_sous_le_meme_parent(self):
        racine = self.creer_dossier("Racine")
        self.creer_dossier("Doublon", racine)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.creer_dossier("Doublon", racine)

    def test_nom_unique_a_la_racine(self):
        self.creer_dossier("Archives")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.creer_dossier("Archives")


class VersionTests(BaseGed):
    def test_numero_unique_par_document(self):
        doc = self.creer_document()
        self.creer_version(doc, 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.creer_version(doc, 1)

    def test_sha256_invalide_refuse(self):
        doc = self.creer_document()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.creer_version(doc, 1, sha256="pas-un-hash")

    def test_validee_exige_validateur_et_date(self):
        doc = self.creer_document()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.creer_version(doc, 1, statut="VALIDEE")

    def test_version_validee_non_modifiable(self):
        doc = self.creer_document()
        v = self.creer_version(
            doc, 1, statut="VALIDEE", validateur=self.user, date_validation=timezone.now()
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Version.objects.filter(pk=v.pk).update(sha256="b" * 64)

    def test_version_validee_non_supprimable(self):
        doc = self.creer_document()
        v = self.creer_version(
            doc, 1, statut="VALIDEE", validateur=self.user, date_validation=timezone.now()
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Version.objects.filter(pk=v.pk).delete()

    def test_version_brouillon_modifiable_puis_validable(self):
        doc = self.creer_document()
        v = self.creer_version(doc, 1)
        Version.objects.filter(pk=v.pk).update(motif="correction")
        Version.objects.filter(pk=v.pk).update(
            statut="VALIDEE", validateur=self.user, date_validation=timezone.now()
        )
        v.refresh_from_db()
        self.assertEqual(v.statut, "VALIDEE")


class DroitAccesTests(BaseGed):
    def test_une_seule_cible(self):
        doc = self.creer_document()
        dossier = Dossier.objects.create(
            nom="D", service=self.service, niveau_confidentialite=self.interne, proprietaire=self.user
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            DroitAcces.objects.create(dossier=dossier, document=doc, utilisateur=self.user, droit="LECTURE")

    def test_un_seul_beneficiaire(self):
        doc = self.creer_document()
        groupe = Group.objects.create(name="Juridique")
        with self.assertRaises(IntegrityError), transaction.atomic():
            DroitAcces.objects.create(document=doc, utilisateur=self.user, groupe=groupe, droit="LECTURE")

    def test_droit_en_double_refuse(self):
        doc = self.creer_document()
        DroitAcces.objects.create(document=doc, utilisateur=self.user, droit="LECTURE")
        with self.assertRaises(IntegrityError), transaction.atomic():
            DroitAcces.objects.create(document=doc, utilisateur=self.user, droit="LECTURE")

    def test_droit_valide(self):
        doc = self.creer_document()
        d = DroitAcces.objects.create(
            document=doc,
            utilisateur=self.user,
            droit="TELECHARGEMENT",
            date_expiration=timezone.now() + timedelta(days=30),
        )
        self.assertIsNotNone(d.pk)
