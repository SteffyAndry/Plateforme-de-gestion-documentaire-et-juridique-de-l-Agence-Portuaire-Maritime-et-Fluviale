from datetime import date

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Service, Utilisateur
from apps.ged.models import Document, Version
from apps.juridique.models import TexteJuridique
from apps.referentiels.models import (
    Autorite,
    NiveauConfidentialite,
    StatutJuridique,
    TypeDocument,
    TypeTexte,
)

from .models import Publication


class BasePublication(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.service = Service.objects.create(code="SJ", libelle="Service juridique", niveau="SERVICE")
        cls.agent = Utilisateur.objects.create_user("agent", "agent@apmf.local", "motdepasse-long-1")
        cls.resp = Utilisateur.objects.create_user("resp", "resp@apmf.local", "motdepasse-long-2")

    def creer_document(self, juridique=True, niveau="public", titre="Texte"):
        return Document.objects.create(
            titre=titre,
            type_document=TypeDocument.objects.get(code="texte_juridique" if juridique else "note"),
            service=self.service,
            proprietaire=self.agent,
            niveau_confidentialite=NiveauConfidentialite.objects.get(code=niveau),
            est_juridique=juridique,
        )

    def creer_version(self, document, validee=True, numero=1):
        extra = {"statut": "VALIDEE", "validateur": self.resp, "date_validation": timezone.now()} if validee else {}
        return Version.objects.create(
            document=document,
            numero=numero,
            fichier_chemin="x",
            nom_original="x.pdf",
            mime="application/pdf",
            taille_octets=1,
            sha256="a" * 64,
            auteur=self.agent,
            **extra,
        )

    def creer_texte_complet(self, document, statut="en_vigueur", **extra):
        valeurs = dict(
            document=document,
            type_texte=TypeTexte.objects.get(code="arrete"),
            numero="2026-041",
            titre_officiel="Arrêté de test",
            date_texte=date(2026, 9, 24),
            autorite=Autorite.objects.get(code="ministere_transports"),
            source="Journal officiel n° 3891",
            statut=StatutJuridique.objects.get(code=statut),
            cree_par=self.agent,
        )
        valeurs.update(extra)
        return TexteJuridique.objects.create(**valeurs)

    def publier(self, document, version, **extra):
        return Publication.objects.create(
            document=document, version=version, publie_par=self.resp, **extra
        )

    def cas_complet(self):
        document = self.creer_document()
        texte = self.creer_texte_complet(document)
        version = self.creer_version(document)
        return document, texte, version


class GardePublicationJuridiqueTests(BasePublication):
    def test_publication_valide(self):
        document, _texte, version = self.cas_complet()
        self.assertEqual(self.publier(document, version).etat, "PUBLIE")

    def test_version_non_validee_refusee(self):
        document = self.creer_document()
        self.creer_texte_complet(document)
        version = self.creer_version(document, validee=False)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.publier(document, version)

    def test_version_d_un_autre_document_refusee(self):
        document, _texte, _version = self.cas_complet()
        autre = self.creer_document(titre="Autre")
        version_autre = self.creer_version(autre)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.publier(document, version_autre)

    def test_source_vide_refusee(self):
        document = self.creer_document()
        self.creer_texte_complet(document, source="  ")
        version = self.creer_version(document)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.publier(document, version)

    def test_statut_non_publiable_refuse(self):
        document = self.creer_document()
        self.creer_texte_complet(document, statut="non_verifie")
        version = self.creer_version(document)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.publier(document, version)

    def test_metadonnees_incompletes_refusees(self):
        document = self.creer_document()
        self.creer_texte_complet(document, date_texte=None)
        version = self.creer_version(document)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.publier(document, version)

    def test_autorite_manquante_refusee(self):
        document = self.creer_document()
        self.creer_texte_complet(document, autorite=None)
        version = self.creer_version(document)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.publier(document, version)

    def test_document_juridique_sans_fiche_refuse(self):
        document = self.creer_document()
        version = self.creer_version(document)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.publier(document, version)

    def test_document_non_actif_refuse(self):
        document, _texte, version = self.cas_complet()
        Document.objects.filter(pk=document.pk).update(etat_cycle="ARCHIVE")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.publier(document, version)


    def test_publication_conserve_le_publicateur(self):
        document, _texte, version = self.cas_complet()

        publication = self.publier(
            document,
            version,
        )

        publication.refresh_from_db()

        self.assertEqual(
            publication.publie_par_id,
            self.resp.pk,
        )

        self.assertEqual(
            publication.etat,
            "PUBLIE",
        )
class GardePublicationNonJuridiqueTests(BasePublication):
    def test_niveau_public_accepte(self):
        document = self.creer_document(juridique=False, niveau="public")
        version = self.creer_version(document)
        self.assertEqual(self.publier(document, version).etat, "PUBLIE")

    def test_niveau_interne_refuse(self):
        document = self.creer_document(juridique=False, niveau="interne")
        version = self.creer_version(document)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.publier(document, version)


class CycleDePublicationTests(BasePublication):

    def test_retrait_conserve_le_motif_et_le_responsable(self):
        document, _texte, version = self.cas_complet()

        publication = self.publier(
            document,
            version,
        )

        self.retirer(
            publication,
            etat="RETIRE",
            motif="Correction juridique",
        )

        publication.refresh_from_db()

        self.assertEqual(
            publication.etat,
            "RETIRE",
        )

        self.assertEqual(
            publication.retire_par_id,
            self.resp.pk,
        )

        self.assertEqual(
            publication.motif_retrait,
            "Correction juridique",
        )

        self.assertIsNotNone(
            publication.date_retrait,
        )


    def retirer(self, publication, etat="RETIRE", motif="Erreur de saisie"):
        Publication.objects.filter(pk=publication.pk).update(
            etat=etat,
            retire_par=self.resp,
            date_retrait=timezone.now(),
            motif_retrait=motif,
        )

    def test_une_seule_publication_active_par_document(self):
        document, _texte, version = self.cas_complet()
        self.publier(document, version)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.publier(document, version)

    def test_republication_apres_retrait(self):
        document, _texte, version = self.cas_complet()
        premiere = self.publier(document, version)
        self.retirer(premiere)
        seconde = self.publier(document, version)
        self.assertEqual(document.publications.count(), 2)
        self.assertEqual(seconde.etat, "PUBLIE")

    def test_retrait_sans_motif_refuse(self):
        document, _texte, version = self.cas_complet()
        publication = self.publier(document, version)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.retirer(publication, motif="")

    def test_suspension_puis_levee(self):
        document, _texte, version = self.cas_complet()
        publication = self.publier(document, version)
        self.retirer(publication, etat="SUSPENDU", motif="Verification en cours")
        Publication.objects.filter(pk=publication.pk).update(
            etat="PUBLIE", retire_par=None, date_retrait=None, motif_retrait=""
        )
        publication.refresh_from_db()
        self.assertEqual(publication.etat, "PUBLIE")

    def test_levee_de_suspension_recontrole_le_statut(self):
        document, texte, version = self.cas_complet()
        publication = self.publier(document, version)
        self.retirer(publication, etat="SUSPENDU", motif="Verification en cours")
        TexteJuridique.objects.filter(pk=texte.pk).update(
            statut=StatutJuridique.objects.get(code="a_verifier")
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Publication.objects.filter(pk=publication.pk).update(
                etat="PUBLIE", retire_par=None, date_retrait=None, motif_retrait=""
            )

    def test_version_publiee_non_modifiable(self):
        document, _texte, version = self.cas_complet()
        publication = self.publier(document, version)
        autre_version = self.creer_version(document, numero=2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Publication.objects.filter(pk=publication.pk).update(version=autre_version)

    def test_publication_non_supprimable(self):
        document, _texte, version = self.cas_complet()
        publication = self.publier(document, version)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Publication.objects.filter(pk=publication.pk).delete()
