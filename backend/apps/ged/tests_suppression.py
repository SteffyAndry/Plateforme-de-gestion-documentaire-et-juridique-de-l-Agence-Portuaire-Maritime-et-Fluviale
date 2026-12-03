from datetime import timedelta
import uuid

from django.core.exceptions import PermissionDenied
from django.utils import timezone

from apps.accounts import roles
from apps.accounts.models import Utilisateur
from apps.ged import fichiers, services as ged_services, suppression
from apps.ged.tests_depot import televerse
from apps.indexation.tests_traitement import pdf_avec_texte
from apps.ged.models import Document, FichierPurgeEnAttente, Version
from apps.juridique.models import RelationJuridique, TexteJuridique
from apps.publication.models import Publication
from apps.referentiels.models import (
    NiveauConfidentialite,
    RegleConservation,
    TypeDocument,
    TypeRelation,
)
from apps.workflow.tests_circuit import BaseCircuit


class SuppressionEligibiliteTests(BaseCircuit):

    def creer_document_juridique(self, titre="Document de purge test"):
        document = self.deposer_texte(titre)
        self.creer_fiche(document)
        return Document.objects.get(pk=document.pk)

    def creer_document_non_juridique(self, titre="Note non juridique de purge"):
        version = ged_services.deposer_document(
            auteur=self.juriste,
            fichier=televerse(
                f"note-{uuid.uuid4().hex}.pdf",
                pdf_avec_texte(f"Contenu non juridique {uuid.uuid4().hex}"),
            ),
            champs={
                "titre": titre,
                "type_document": TypeDocument.objects.get(code="note"),
                "service": self.service_a,
                "niveau_confidentialite": NiveauConfidentialite.objects.get(code="public"),
                "est_juridique": False,
            },
        )
        return Document.objects.get(pk=version.document_id)

    def creer_regle(
        self,
        code="purge_test",
        sort_final=RegleConservation.SortFinal.DESTRUCTION,
        actif=True,
    ):
        return RegleConservation.objects.create(
            code=code,
            libelle="Regle de destruction de test",
            description="Regle utilisee uniquement dans les tests.",
            sort_final=sort_final,
            duree_mois=120,
            actif=actif,
        )

    def rendre_eligible(self, document, echeance=None, regle=None):
        regle = regle or self.creer_regle()

        document.regle_conservation = regle
        document.conservation_jusqua = (
            echeance or (timezone.localdate() - timedelta(days=1))
        )
        document.save(
            update_fields=["regle_conservation", "conservation_jusqua"]
        )

        return Document.objects.select_related(
            "regle_conservation"
        ).get(pk=document.pk)

    def verifier_refus(self, document, acteur=None, motif="Motif de test"):
        with self.assertRaises(suppression.SuppressionDefinitiveRefusee):
            suppression.verifier_eligibilite(
                document,
                acteur or self.responsable,
                motif,
            )

    def test_document_eligible_sans_etre_supprime(self):
        document = self.creer_document_juridique()
        document = self.rendre_eligible(document)

        version = Version.objects.get(document=document)
        chemin = fichiers.chemin_absolu(version.fichier_chemin)

        resultat = suppression.verifier_eligibilite(
            document,
            self.responsable,
            "Decision de destruction apres conservation",
        )

        self.assertEqual(resultat["document_public_id"], str(document.public_id))
        self.assertEqual(resultat["nombre_versions"], 1)
        self.assertEqual(resultat["nombre_fichiers"], 1)
        self.assertEqual(resultat["regle_conservation"], "purge_test")

        # Le controle d'eligibilite ne supprime aucune donnee.
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())
        self.assertTrue(Version.objects.filter(pk=version.pk).exists())
        self.assertTrue(chemin.is_file())
        self.assertFalse(FichierPurgeEnAttente.objects.exists())

    def test_agent_juridique_refuse(self):
        document = self.creer_document_juridique()
        document = self.rendre_eligible(document)

        with self.assertRaises(PermissionDenied):
            suppression.verifier_eligibilite(
                document, self.juriste, "Tentative agent"
            )

    def test_administrateur_systeme_refuse(self):
        document = self.creer_document_juridique()
        document = self.rendre_eligible(document)
        admin = self.creer_utilisateur(
            "admin_purge_test",
            roles.ADMIN_SYSTEME,
        )

        with self.assertRaises(PermissionDenied):
            suppression.verifier_eligibilite(
                document, admin, "Tentative administrateur"
            )

    def test_superutilisateur_sans_role_juridique_refuse(self):
        document = self.creer_document_juridique()
        document = self.rendre_eligible(document)

        superuser = Utilisateur.objects.create_user(
            "superuser_purge_test",
            "superuser_purge_test@apmf.local",
            "motdepasse-long-1",
            is_staff=True,
            is_superuser=True,
        )

        with self.assertRaises(PermissionDenied):
            suppression.verifier_eligibilite(
                document, superuser, "Tentative superutilisateur"
            )

    def test_motif_vide_refuse(self):
        document = self.creer_document_juridique()
        document = self.rendre_eligible(document)

        self.verifier_refus(document, motif="   ")

    def test_motif_trop_long_refuse(self):
        document = self.creer_document_juridique()
        document = self.rendre_eligible(document)

        self.verifier_refus(document, motif="A" * 2001)

    def test_document_non_juridique_sans_fiche_est_eligible(self):
        document = self.creer_document_non_juridique()
        document = self.rendre_eligible(document)

        self.assertFalse(document.est_juridique)
        self.assertFalse(TexteJuridique.objects.filter(document=document).exists())

        resultat = suppression.verifier_eligibilite(
            document,
            self.responsable,
            "Motif de purge d'une note non juridique après conservation",
        )

        self.assertEqual(resultat["document_public_id"], str(document.public_id))
        self.assertEqual(resultat["nombre_versions"], 1)
        self.assertEqual(resultat["regle_conservation"], "purge_test")

    def test_document_non_juridique_avec_fiche_incoherente_refuse(self):
        document = self.creer_document_juridique()
        Document.objects.filter(pk=document.pk).update(est_juridique=False)
        document.refresh_from_db()
        document = self.rendre_eligible(document)

        self.verifier_refus(document)

    def test_document_sans_regle_est_eligible(self):
        document = self.creer_document_juridique()

        resultat = suppression.verifier_eligibilite(
            document,
            self.responsable,
            "Suppression sans regle de conservation.",
        )

        self.assertIsNone(resultat["regle_conservation"])
        self.assertIsNone(resultat["conservation_jusqua"])
        self.assertEqual(resultat["nombre_versions"], 1)

    def test_regle_inactive_ne_bloque_pas_la_suppression(self):
        document = self.creer_document_juridique()
        regle = self.creer_regle(actif=False)
        document = self.rendre_eligible(document, regle=regle)

        resultat = suppression.verifier_eligibilite(
            document,
            self.responsable,
            "Regle inactive non bloquante.",
        )

        self.assertEqual(resultat["regle_conservation"], regle.code)

    def test_regles_archivage_et_examen_ne_bloquent_pas(self):
        cas = [
            ("purge_archivage_test", RegleConservation.SortFinal.ARCHIVAGE),
            ("purge_examen_test", RegleConservation.SortFinal.EXAMEN),
        ]

        for code, sort_final in cas:
            with self.subTest(sort_final=sort_final):
                document = self.creer_document_juridique()
                regle = self.creer_regle(
                    code=code,
                    sort_final=sort_final,
                )
                document = self.rendre_eligible(document, regle=regle)

                resultat = suppression.verifier_eligibilite(
                    document,
                    self.responsable,
                    "Sort final non bloquant.",
                )

                self.assertEqual(resultat["regle_conservation"], code)

    def test_date_de_conservation_absente_ne_bloque_pas(self):
        document = self.creer_document_juridique()
        regle = self.creer_regle()
        document = self.rendre_eligible(document, regle=regle)

        Document.objects.filter(pk=document.pk).update(
            conservation_jusqua=None
        )
        document.refresh_from_db()

        resultat = suppression.verifier_eligibilite(
            document,
            self.responsable,
            "Echeance absente non bloquante.",
        )

        self.assertIsNone(resultat["conservation_jusqua"])

    def test_date_future_ne_bloque_pas(self):
        document = self.creer_document_juridique()
        echeance = timezone.localdate() + timedelta(days=30)
        document = self.rendre_eligible(document, echeance=echeance)

        resultat = suppression.verifier_eligibilite(
            document,
            self.responsable,
            "Echeance future non bloquante.",
        )

        self.assertEqual(
            resultat["conservation_jusqua"],
            echeance.isoformat(),
        )

    def test_date_du_jour_acceptee(self):
        document = self.creer_document_juridique()
        document = self.rendre_eligible(
            document,
            echeance=timezone.localdate(),
        )

        resultat = suppression.verifier_eligibilite(
            document, self.responsable, "Echeance atteinte"
        )

        self.assertEqual(
            resultat["conservation_jusqua"],
            timezone.localdate().isoformat(),
        )

    def test_publication_active_refusee(self):
        document = self.texte_publie()
        document = self.rendre_eligible(document)

        self.assertTrue(
            Publication.objects.filter(
                document=document,
                etat=Publication.Etat.PUBLIE,
            ).exists()
        )

        self.verifier_refus(document)

    def test_publication_suspendue_refusee(self):
        document = self.texte_publie()
        self.agir(
            "suspendre",
            document,
            self.responsable,
            "Suspension de test",
        )
        document = self.rendre_eligible(document)

        self.assertTrue(
            Publication.objects.filter(
                document=document,
                etat=Publication.Etat.SUSPENDU,
            ).exists()
        )

        self.verifier_refus(document)

    def test_relation_juridique_sortante_est_auditee_sans_bloquer(self):
        document = self.creer_document_juridique("Texte source")
        cible = self.creer_document_juridique("Texte cible")

        relation = RelationJuridique.objects.create(
            texte_source=document.texte_juridique,
            texte_cible=cible.texte_juridique,
            type_relation=TypeRelation.objects.get(code="modifie"),
            cree_par=self.juriste,
        )

        resultat = suppression.verifier_eligibilite(
            document,
            self.responsable,
            "Relation sortante conservee dans l'audit.",
            inclure_relations=True,
        )

        self.assertEqual(resultat["nombre_relations_juridiques"], 1)
        self.assertEqual(
            resultat["_relations_juridiques"][0]["relation_id"],
            relation.pk,
        )
        self.assertTrue(RelationJuridique.objects.filter(pk=relation.pk).exists())

    def test_relation_juridique_entrante_est_auditee_sans_bloquer(self):
        document = self.creer_document_juridique("Texte cible")
        source = self.creer_document_juridique("Texte source")

        relation = RelationJuridique.objects.create(
            texte_source=source.texte_juridique,
            texte_cible=document.texte_juridique,
            type_relation=TypeRelation.objects.get(code="modifie"),
            cree_par=self.juriste,
        )

        resultat = suppression.verifier_eligibilite(
            document,
            self.responsable,
            "Relation entrante conservee dans l'audit.",
            inclure_relations=True,
        )

        self.assertEqual(resultat["nombre_relations_juridiques"], 1)
        self.assertEqual(
            resultat["_relations_juridiques"][0]["relation_id"],
            relation.pk,
        )
        self.assertTrue(RelationJuridique.objects.filter(pk=relation.pk).exists())

    def test_fichier_absent_est_accepte_et_signale(self):
        document = self.creer_document_juridique()
        document = self.rendre_eligible(document)

        version = Version.objects.get(document=document)
        chemin = fichiers.chemin_absolu(version.fichier_chemin)
        chemin.unlink()

        resultat = suppression.verifier_eligibilite(
            document,
            self.responsable,
            "Fichier physique deja absent.",
            inclure_fichiers=True,
        )

        self.assertEqual(resultat["nombre_versions"], 1)
        self.assertEqual(resultat["nombre_fichiers"], 1)
        self.assertEqual(
            resultat["_fichiers_sha256"],
            {version.fichier_chemin: version.sha256},
        )
        self.assertEqual(
            resultat["_fichiers_absents"],
            [{
                "numero_version": version.numero,
                "chemin": version.fichier_chemin,
                "sha256_enregistree": version.sha256,
                "etat": "ABSENT_NON_VERIFIABLE",
            }],
        )

        # Le diagnostic ne supprime encore aucune donnée.
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())
        self.assertTrue(Version.objects.filter(pk=version.pk).exists())
        self.assertFalse(chemin.exists())
        self.assertFalse(FichierPurgeEnAttente.objects.exists())

    def test_diagnostic_signale_fichier_absent_sans_bloquer(self):
        document = self.creer_document_juridique()
        document = self.rendre_eligible(document)

        version = Version.objects.get(document=document)
        fichiers.chemin_absolu(version.fichier_chemin).unlink()

        resultat = suppression.diagnostiquer_eligibilite(
            document,
            self.responsable,
        )

        controle = next(
            item for item in resultat["checks"]
            if item["code"] == "fichiers"
        )

        self.assertTrue(controle["ok"])
        self.assertTrue(resultat["eligible"])
        self.assertIn("absent", controle["detail"].lower())
        self.assertIn("ne peut pas etre verifiee", controle["detail"].lower())

    def test_fichier_modifie_refuse(self):
        document = self.creer_document_juridique()
        document = self.rendre_eligible(document)

        version = Version.objects.get(document=document)
        chemin = fichiers.chemin_absolu(version.fichier_chemin)
        chemin.write_bytes(b"contenu modifie pour le test")

        self.verifier_refus(document)

    def test_fichier_deja_dans_la_file_refuse(self):
        document = self.creer_document_juridique()
        document = self.rendre_eligible(document)

        version = Version.objects.get(document=document)

        FichierPurgeEnAttente.objects.create(
            document_public_id=document.public_id,
            chemin=version.fichier_chemin,
            sha256=version.sha256,
        )

        self.verifier_refus(document)