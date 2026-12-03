import uuid
from datetime import timedelta
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.ged import fichiers, purge, securite_purge, suppression
from apps.ged.models import Document, FichierPurgeEnAttente, Version
from apps.juridique.models import RelationJuridique, StatutHistorique, TexteJuridique
from apps.notifications.models import Notification
from apps.publication.models import Publication
from apps.referentiels.models import RegleConservation, TypeRelation
from apps.workflow.models import WorkflowInstance
from apps.workflow.tests_circuit import BaseCircuit


class MoteurPurgeIntegrationTests(BaseCircuit):
    """Tests d'intégration du moteur SQL et du service Django de purge."""

    def creer_regle_purge(self):
        return RegleConservation.objects.create(
            code="purge_integration_test",
            libelle="Règle de destruction pour test d'intégration",
            description="Règle exclusivement réservée aux tests.",
            actif=True,
            duree_mois=120,
            sort_final=RegleConservation.SortFinal.DESTRUCTION,
        )

    def creer_document_eligible(self, avec_publication=False):
        if avec_publication:
            document = self.texte_publie()
            self.agir(
                "retirer",
                document,
                self.responsable,
                "Retrait préalable au test de suppression définitive",
            )
        else:
            document = self.deposer_texte("Document de purge intégration")
            self.creer_fiche(document)

        regle = self.creer_regle_purge()

        Document.objects.filter(pk=document.pk).update(
            regle_conservation=regle,
            conservation_jusqua=timezone.localdate() - timedelta(days=1),
        )

        return Document.objects.get(pk=document.pk)

    def test_purge_complete_accepte_un_fichier_deja_absent(self):
        from django.core.management import call_command

        document = self.creer_document_eligible(avec_publication=True)
        public_id = document.public_id

        version = Version.objects.get(document=document)
        chemin = fichiers.chemin_absolu(version.fichier_chemin)

        self.assertTrue(chemin.is_file())
        chemin.unlink()

        resultat = purge.supprimer_definitivement(
            document.pk,
            self.responsable,
            "Suppression de test avec fichier physique deja absent.",
        )

        self.assertEqual(resultat["nombre_versions"], 1)
        self.assertEqual(resultat["nombre_fichiers_en_attente"], 1)
        self.assertFalse(Document.objects.filter(pk=document.pk).exists())
        self.assertFalse(Version.objects.filter(pk=version.pk).exists())
        self.assertFalse(chemin.exists())

        entree = FichierPurgeEnAttente.objects.get(
            document_public_id=public_id,
            chemin=version.fichier_chemin,
        )
        self.assertEqual(entree.sha256, version.sha256)

        evenement = AuditLog.objects.get(
            action=AuditLog.Action.SUPPRESSION_DEFINITIVE,
            objet_type="ged.document",
            objet_id=str(public_id),
        )

        self.assertEqual(
            evenement.ancienne_valeur["nombre_fichiers_absents"],
            1,
        )
        self.assertEqual(
            evenement.ancienne_valeur["fichiers_absents"][0]["sha256_enregistree"],
            version.sha256,
        )
        self.assertEqual(
            evenement.ancienne_valeur["fichiers_absents"][0]["etat"],
            "ABSENT_NON_VERIFIABLE",
        )

        # Le nettoyeur doit finaliser la tâche même si le fichier est déjà absent.
        call_command("nettoyer_fichiers_purge", limite=10, verbosity=0)

        self.assertFalse(
            FichierPurgeEnAttente.objects.filter(pk=entree.pk).exists()
        )
        self.assertFalse(chemin.exists())

    def test_purge_complete_conserve_les_archives_et_le_fichier(self):
        document = self.creer_document_eligible(avec_publication=True)
        public_id = document.public_id

        version = Version.objects.get(document=document)
        chemin_absolu = fichiers.chemin_absolu(version.fichier_chemin)

        self.assertTrue(chemin_absolu.is_file())

        texte = TexteJuridique.objects.get(document=document)
        historique_ids = list(
            StatutHistorique.objects.filter(texte=texte)
            .values_list("pk", flat=True)
        )
        self.assertTrue(historique_ids)

        publication_ids = list(
            Publication.objects.filter(document=document)
            .values_list("pk", flat=True)
        )
        self.assertTrue(publication_ids)

        workflow = WorkflowInstance.objects.get(document=document)
        workflow_id = workflow.pk
        nombre_transitions = workflow.transitions.count()

        anciennes_notifications = list(
            Notification.objects.filter(
                objet_type="ged.document",
                objet_id=str(public_id),
            ).values_list("pk", flat=True)
        )

        resultat = purge.supprimer_definitivement(
            document.pk,
            self.responsable,
            "Décision juridique de destruction après échéance.",
        )

        self.assertEqual(resultat["nombre_versions"], 1)
        self.assertEqual(resultat["nombre_fichiers_en_attente"], 1)
        self.assertGreaterEqual(resultat["notifications_creees"], 1)

        # Les données GED ciblées ont disparu.
        self.assertFalse(Document.objects.filter(pk=document.pk).exists())
        self.assertFalse(Version.objects.filter(pk=version.pk).exists())
        self.assertFalse(TexteJuridique.objects.filter(pk=texte.pk).exists())

        # Le fichier physique n'est jamais supprimé par le service.
        self.assertTrue(chemin_absolu.is_file())

        entree = FichierPurgeEnAttente.objects.get(
            document_public_id=public_id,
            chemin=version.fichier_chemin,
        )
        self.assertEqual(entree.sha256, version.sha256)

        # Les publications sont conservées mais détachées.
        publications = Publication.objects.filter(pk__in=publication_ids)
        self.assertEqual(publications.count(), len(publication_ids))
        for publication in publications:
            self.assertIsNone(publication.document_id)
            self.assertIsNone(publication.version_id)
            self.assertEqual(
                publication.document_public_id_snapshot,
                public_id,
            )

        # Les historiques de statut restent conservés.
        historiques = StatutHistorique.objects.filter(pk__in=historique_ids)
        self.assertEqual(historiques.count(), len(historique_ids))
        for historique in historiques:
            self.assertIsNone(historique.texte_id)
            self.assertEqual(
                historique.texte_public_id_snapshot,
                texte.public_id,
            )

        # Le workflow et ses transitions restent dans la base.
        instance = WorkflowInstance.objects.get(pk=workflow_id)
        self.assertIsNone(instance.document_id)
        self.assertEqual(instance.document_public_id_snapshot, public_id)
        self.assertEqual(instance.transitions.count(), nombre_transitions)

        # Les anciennes notifications ne sont pas supprimées.
        for notification_id in anciennes_notifications:
            notification = Notification.objects.get(pk=notification_id)
            self.assertEqual(notification.objet_type, "")
            self.assertEqual(notification.objet_id, "")

        # Un événement d'audit append-only est créé avec l'identité publique.
        evenement = AuditLog.objects.get(
            action=AuditLog.Action.SUPPRESSION_DEFINITIVE,
            objet_type="ged.document",
            objet_id=str(public_id),
        )
        self.assertEqual(
            evenement.nouvelle_valeur["motif"],
            "Décision juridique de destruction après échéance.",
        )
        self.assertTrue(evenement.hash_courant)

        # La notification de suppression n'a aucun lien vers le document.
        notification_suppression = Notification.objects.filter(
            type=Notification.Type.DOCUMENT_SUPPRIME,
            message__contains=texte.titre_officiel,
        )
        self.assertTrue(notification_suppression.exists())
        self.assertFalse(
            notification_suppression.exclude(
                objet_type="",
                objet_id="",
            ).exists()
        )

    def test_purge_acceptee_sans_regle_et_avec_echeance_future(self):
        document = self.creer_document_eligible()

        Document.objects.filter(pk=document.pk).update(
            regle_conservation=None,
            conservation_jusqua=timezone.localdate() + timedelta(days=90),
        )

        document.refresh_from_db()

        resultat = purge.supprimer_definitivement(
            document.pk,
            self.responsable,
            "Suppression apres retrait des publications, sans regle associee.",
        )

        self.assertFalse(Document.objects.filter(pk=document.pk).exists())
        self.assertEqual(resultat["nombre_versions"], 1)

        evenement = AuditLog.objects.get(
            action=AuditLog.Action.SUPPRESSION_DEFINITIVE,
            objet_type="ged.document",
            objet_id=str(document.public_id),
        )

        self.assertIsNone(evenement.ancienne_valeur["regle_conservation"])
        self.assertEqual(
            evenement.ancienne_valeur["conservation_jusqua"],
            (timezone.localdate() + timedelta(days=90)).isoformat(),
        )

    def test_purge_archive_relations_sans_supprimer_le_document_associe(self):
        document = self.creer_document_eligible()

        document_cible = self.deposer_texte("Document cible conserve")
        self.creer_fiche(document_cible)

        texte_source = TexteJuridique.objects.get(document=document)
        texte_cible = TexteJuridique.objects.get(document=document_cible)

        relation = RelationJuridique.objects.create(
            texte_source=texte_source,
            texte_cible=texte_cible,
            type_relation=TypeRelation.objects.get(code="modifie"),
            cree_par=self.juriste,
        )

        public_id_cible = document_cible.public_id
        public_id_source = document.public_id

        resultat = purge.supprimer_definitivement(
            document.pk,
            self.responsable,
            "Suppression du document source avec archivage de la relation.",
        )

        self.assertFalse(Document.objects.filter(public_id=public_id_source).exists())
        self.assertTrue(Document.objects.filter(public_id=public_id_cible).exists())
        self.assertTrue(TexteJuridique.objects.filter(pk=texte_cible.pk).exists())
        self.assertFalse(RelationJuridique.objects.filter(pk=relation.pk).exists())

        self.assertEqual(
            resultat["nombre_relations_juridiques_supprimees"],
            1,
        )

        evenement = AuditLog.objects.get(
            action=AuditLog.Action.SUPPRESSION_DEFINITIVE,
            objet_type="ged.document",
            objet_id=str(public_id_source),
        )

        relations_archivees = evenement.ancienne_valeur["relations_juridiques"]

        self.assertEqual(len(relations_archivees), 1)
        self.assertEqual(
            relations_archivees[0]["relation_id"],
            relation.pk,
        )
        self.assertEqual(
            relations_archivees[0]["texte_cible"]["document_public_id"],
            str(public_id_cible),
        )

    def test_signature_hmac_invalide_refuse_la_purge(self):
        document = self.creer_document_eligible()
        version = Version.objects.get(document=document)
        chemin_absolu = fichiers.chemin_absolu(version.fichier_chemin)

        nonce = uuid.uuid4()

        # La signature et l'appel SQL doivent appartenir à la même transaction.
        with self.assertRaisesRegex(
            DatabaseError,
            "Signature HMAC invalide",
        ):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT txid_current()")
                    transaction_id = int(cursor.fetchone()[0])

                signature_correcte = securite_purge.signer_autorisation(
                    transaction_id,
                    document.pk,
                    document.public_id,
                    self.responsable.pk,
                    nonce,
                )

                signature_invalide = (
                    ("0" if signature_correcte[0] != "0" else "1")
                    + signature_correcte[1:]
                )

                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT public.ged_purger_document(
                            %s, %s, %s, %s, %s, %s
                        )
                        """,
                        [
                            document.pk,
                            document.public_id,
                            self.responsable.pk,
                            nonce,
                            signature_invalide,
                            "Test de signature invalide",
                        ],
                    )

        # Le refus ne doit supprimer ni document, ni version, ni fichier.
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())
        self.assertTrue(Version.objects.filter(pk=version.pk).exists())
        self.assertTrue(chemin_absolu.is_file())

        self.assertFalse(
            FichierPurgeEnAttente.objects.filter(
                document_public_id=document.public_id
            ).exists()
        )

    def test_echec_audit_annule_la_purge_et_les_notifications(self):
        document = self.creer_document_eligible(avec_publication=True)
        public_id = document.public_id
        version = Version.objects.get(document=document)
        chemin_absolu = fichiers.chemin_absolu(version.fichier_chemin)

        notifications_avant = Notification.objects.filter(
            type=Notification.Type.DOCUMENT_SUPPRIME
        ).count()

        audit_avant = AuditLog.objects.filter(
            action=AuditLog.Action.SUPPRESSION_DEFINITIVE,
            objet_id=str(public_id),
        ).count()

        with patch(
            "apps.ged.purge.journaliser",
            side_effect=RuntimeError("Échec d'audit simulé"),
        ):
            with self.assertRaisesRegex(RuntimeError, "Échec d'audit simulé"):
                purge.supprimer_definitivement(
                    document.pk,
                    self.responsable,
                    "Test du rollback transactionnel.",
                )

        # La transaction complète a été annulée.
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())
        self.assertTrue(Version.objects.filter(pk=version.pk).exists())
        self.assertTrue(chemin_absolu.is_file())

        self.assertFalse(
            FichierPurgeEnAttente.objects.filter(
                document_public_id=public_id
            ).exists()
        )

        self.assertEqual(
            Notification.objects.filter(
                type=Notification.Type.DOCUMENT_SUPPRIME
            ).count(),
            notifications_avant,
        )

        self.assertEqual(
            AuditLog.objects.filter(
                action=AuditLog.Action.SUPPRESSION_DEFINITIVE,
                objet_id=str(public_id),
            ).count(),
            audit_avant,
        )

    def test_verification_python_refuse_document_sans_fiche(self):
        document = self.deposer_texte("Document sans fiche juridique")
        regle = self.creer_regle_purge()

        Document.objects.filter(pk=document.pk).update(
            regle_conservation=regle,
            conservation_jusqua=timezone.localdate() - timedelta(days=1),
        )
        document.refresh_from_db()

        with self.assertRaises(suppression.SuppressionDefinitiveRefusee):
            suppression.verifier_eligibilite(
                document,
                self.responsable,
                "Test document sans fiche",
            )

        self.assertTrue(Document.objects.filter(pk=document.pk).exists())