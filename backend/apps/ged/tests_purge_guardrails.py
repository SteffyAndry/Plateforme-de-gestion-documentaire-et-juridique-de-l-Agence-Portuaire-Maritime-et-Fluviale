import uuid

from django.db import IntegrityError, connection, transaction
from django.test import tag

from apps.ged.models import Document, Version
from apps.juridique.models import StatutHistorique
from apps.publication.models import Publication
from apps.workflow.models import WorkflowInstance
from apps.workflow.tests_circuit import BaseCircuit


class PurgeGuardrailsTests(BaseCircuit):
    """
    Tests PostgreSQL des protections introduites par ged.0005.

    Le contexte privé est inséré directement dans ces tests avec le compte
    propriétaire de la base. Cela simule uniquement le contexte que créera
    le futur exécuteur SECURITY DEFINER. Ce mécanisme ne doit pas être
    accessible au rôle jdoc_app.
    """

    def creer_document_juridique(self, titre="Document purge garde"):
        document = self.deposer_texte(titre)
        self.creer_fiche(document)
        return Document.objects.get(pk=document.pk)

    def creer_document_avec_historique(self):
        # L'historique juridique est produit lors de la validation.
        document = self.jusqu_a_validation()
        self.agir("valider", document, self.responsable)
        return Document.objects.get(pk=document.pk)

    def assert_sql_refuse(self, sql, params, message):
        """
        Vérifie qu'un déclencheur PostgreSQL refuse l'opération
        avec le message attendu, et non simplement qu'une FK échoue.
        """
        with self.assertRaises(IntegrityError) as contexte:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(sql, params)

        self.assertIn(message, str(contexte.exception))

    def assert_update_refuse(self, queryset, message, **valeurs):
        with self.assertRaises(IntegrityError) as contexte:
            with transaction.atomic():
                queryset.update(**valeurs)

        self.assertIn(message, str(contexte.exception))

    def creer_contexte_purge_simule(self, document, acteur=None):
        """
        Simule le contexte interne du futur exécuteur SQL.

        À utiliser uniquement dans la base de test, avec jdoc_owner.
        La fonction purge_autorise vérifie le PID, la transaction,
        le document, l'activité et le groupe exact de l'acteur.
        """
        acteur = acteur or self.responsable

        if not connection.in_atomic_block:
            raise RuntimeError(
                "Le contexte de purge de test doit être créé dans une transaction."
            )

        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_backend_pid(), txid_current()"
            )
            pid, transaction_id = cursor.fetchone()

            cursor.execute(
                """
                INSERT INTO jdoc_private.purge_context
                    (backend_pid, transaction_id, document_id, actor_id, nonce)
                VALUES (%s, %s, %s, %s, %s)
                """,
                [
                    pid,
                    transaction_id,
                    document.pk,
                    acteur.pk,
                    uuid.uuid4(),
                ],
            )

    # --------------------------------------------------------
    # DOCUMENT ET FICHE JURIDIQUE
    # --------------------------------------------------------

    def test_suppression_directe_document_refusee(self):
        document = self.creer_document_juridique()

        self.assert_sql_refuse(
            "DELETE FROM public.ged_document WHERE id = %s",
            [document.pk],
            "autorisation de purge absente",
        )

        self.assertTrue(
            Document.objects.filter(pk=document.pk).exists()
        )

    def test_suppression_directe_fiche_juridique_refusee(self):
        document = self.creer_document_juridique()
        texte = document.texte_juridique

        self.assert_sql_refuse(
            """
            DELETE FROM public.juridique_textejuridique
            WHERE id = %s
            """,
            [texte.pk],
            "hors purge autorisee",
        )

    # --------------------------------------------------------
    # VERSIONS
    # --------------------------------------------------------

    def test_suppression_directe_version_brouillon_refusee(self):
        document = self.creer_document_juridique()
        version = Version.objects.get(document=document)

        self.assertEqual(version.statut, "BROUILLON")

        self.assert_sql_refuse(
            "DELETE FROM public.ged_version WHERE id = %s",
            [version.pk],
            "exige une purge autorisee",
        )

        self.assertTrue(
            Version.objects.filter(pk=version.pk).exists()
        )

    def test_suppression_directe_version_validee_refusee(self):
        document = self.jusqu_a_validation()
        self.agir("valider", document, self.responsable)

        version = Version.objects.get(document=document)
        version.refresh_from_db()

        self.assertEqual(version.statut, "VALIDEE")

        self.assert_sql_refuse(
            "DELETE FROM public.ged_version WHERE id = %s",
            [version.pk],
            "exige une purge autorisee",
        )

        self.assertTrue(
            Version.objects.filter(pk=version.pk).exists()
        )

    # --------------------------------------------------------
    # PUBLICATIONS
    # --------------------------------------------------------

    def test_creation_publication_remplit_les_instantanes(self):
        document = self.texte_publie()
        publication = Publication.objects.get(document=document)
        version = Version.objects.get(document=document)

        publication.refresh_from_db()

        self.assertEqual(
            publication.document_public_id_snapshot,
            document.public_id,
        )
        self.assertEqual(
            publication.document_titre_snapshot,
            document.titre,
        )
        self.assertEqual(
            publication.document_reference_snapshot,
            document.reference,
        )
        self.assertEqual(
            publication.version_numero_snapshot,
            version.numero,
        )
        self.assertEqual(
            publication.version_sha256_snapshot,
            version.sha256,
        )

    def test_detachement_publication_refuse_sans_contexte(self):
        document = self.texte_publie()
        self.agir(
            "retirer",
            document,
            self.responsable,
            "Retrait préalable au test de purge",
        )

        publication = Publication.objects.get(document=document)
        self.assertEqual(publication.etat, Publication.Etat.RETIRE)

        self.assert_update_refuse(
            Publication.objects.filter(pk=publication.pk),
            "Detachement de publication refuse",
            document=None,
            version=None,
        )

        publication.refresh_from_db()
        self.assertEqual(publication.document_id, document.pk)
        self.assertIsNotNone(publication.version_id)

    @tag("jdoc_owner_privileged")
    def test_detachement_publication_autorise_puis_archive_immuable(self):
        document = self.texte_publie()
        self.agir(
            "retirer",
            document,
            self.responsable,
            "Retrait préalable au test de purge autorisée",
        )

        publication = Publication.objects.get(document=document)
        self.assertEqual(publication.etat, Publication.Etat.RETIRE)

        with transaction.atomic():
            self.creer_contexte_purge_simule(document)

            Publication.objects.filter(pk=publication.pk).update(
                document=None,
                version=None,
            )

            publication.refresh_from_db()

            self.assertIsNone(publication.document_id)
            self.assertIsNone(publication.version_id)
            self.assertEqual(
                publication.document_public_id_snapshot,
                document.public_id,
            )

            self.assert_update_refuse(
                Publication.objects.filter(pk=publication.pk),
                "Une publication detachee est immuable",
                motif_retrait="Tentative de modification",
            )

    def test_modification_instantane_publication_refusee(self):
        document = self.texte_publie()
        publication = Publication.objects.get(document=document)

        self.assert_update_refuse(
            Publication.objects.filter(pk=publication.pk),
            "instantanes de publication sont proteges",
            document_titre_snapshot="Titre falsifié",
        )

    # --------------------------------------------------------
    # HISTORIQUES JURIDIQUES
    # --------------------------------------------------------

    def obtenir_historique(self, document):
        historique = (
            StatutHistorique.objects
            .filter(texte_id=document.texte_juridique.pk)
            .order_by("pk")
            .first()
        )

        self.assertIsNotNone(
            historique,
            "La création de la fiche devrait produire un historique de statut.",
        )

        return historique

    def test_creation_historique_remplit_les_instantanes(self):
        document = self.creer_document_avec_historique()
        texte = document.texte_juridique
        historique = self.obtenir_historique(document)

        historique.refresh_from_db()

        self.assertEqual(
            historique.texte_public_id_snapshot,
            texte.public_id,
        )
        self.assertEqual(
            historique.texte_numero_snapshot,
            texte.numero,
        )
        self.assertEqual(
            historique.texte_titre_snapshot,
            texte.titre_officiel,
        )
        self.assertEqual(
            historique.texte_date_snapshot,
            texte.date_texte,
        )

    def test_detachement_historique_refuse_sans_contexte(self):
        document = self.creer_document_avec_historique()
        historique = self.obtenir_historique(document)

        self.assert_update_refuse(
            StatutHistorique.objects.filter(pk=historique.pk),
            "Detachement de l'historique refuse",
            texte=None,
        )

    @tag("jdoc_owner_privileged")
    def test_detachement_historique_autorise_puis_immuable(self):
        document = self.creer_document_avec_historique()
        historique = self.obtenir_historique(document)

        with transaction.atomic():
            self.creer_contexte_purge_simule(document)

            StatutHistorique.objects.filter(pk=historique.pk).update(
                texte=None
            )

            historique.refresh_from_db()

            self.assertIsNone(historique.texte_id)
            self.assertEqual(
                historique.texte_public_id_snapshot,
                document.texte_juridique.public_id,
            )

            self.assert_update_refuse(
                StatutHistorique.objects.filter(pk=historique.pk),
                "Un historique detache est immuable",
                motif="Modification interdite",
            )

    def test_suppression_historique_directe_refusee(self):
        document = self.creer_document_avec_historique()
        historique = self.obtenir_historique(document)

        self.assert_sql_refuse(
            """
            DELETE FROM public.juridique_statuthistorique
            WHERE id = %s
            """,
            [historique.pk],
            "Un historique de statut ne peut pas etre supprime",
        )

    def test_modification_instantane_historique_refusee(self):
        document = self.creer_document_avec_historique()
        historique = self.obtenir_historique(document)

        self.assert_update_refuse(
            StatutHistorique.objects.filter(pk=historique.pk),
            "instantanes de l'historique sont proteges",
            texte_titre_snapshot="Titre falsifié",
        )

    # --------------------------------------------------------
    # WORKFLOW
    # --------------------------------------------------------

    def test_creation_workflow_remplit_snapshot_et_transition_normale(self):
        document = self.deposer_texte()
        self.creer_fiche(document)

        # Le circuit crée l'instance lors de sa première action.
        self.agir("preparer", document)

        instance = WorkflowInstance.objects.get(document=document)
        instance.refresh_from_db()

        self.assertEqual(
            instance.document_public_id_snapshot,
            document.public_id,
        )
        self.assertEqual(instance.etat, WorkflowInstance.Etat.PREPARATION)

    def test_detachement_workflow_refuse_sans_contexte(self):
        document = self.deposer_texte()
        self.creer_fiche(document)
        self.agir("preparer", document)
        instance = WorkflowInstance.objects.get(document=document)

        self.assert_update_refuse(
            WorkflowInstance.objects.filter(pk=instance.pk),
            "Detachement du workflow refuse",
            document=None,
        )

    @tag("jdoc_owner_privileged")
    def test_detachement_workflow_autorise_puis_immuable(self):
        document = self.deposer_texte()
        self.creer_fiche(document)
        self.agir("preparer", document)
        instance = WorkflowInstance.objects.get(document=document)

        with transaction.atomic():
            self.creer_contexte_purge_simule(document)

            WorkflowInstance.objects.filter(pk=instance.pk).update(
                document=None
            )

            instance.refresh_from_db()

            self.assertIsNone(instance.document_id)
            self.assertEqual(
                instance.document_public_id_snapshot,
                document.public_id,
            )

            self.assert_update_refuse(
                WorkflowInstance.objects.filter(pk=instance.pk),
                "Une instance de workflow detachee est immuable",
                etat=WorkflowInstance.Etat.RETIRE,
            )

    def test_suppression_workflow_directe_refusee(self):
        document = self.deposer_texte()
        self.creer_fiche(document)
        self.agir("preparer", document)
        instance = WorkflowInstance.objects.get(document=document)

        self.assert_sql_refuse(
            """
            DELETE FROM public.workflow_workflowinstance
            WHERE id = %s
            """,
            [instance.pk],
            "Une instance de workflow doit etre conservee",
        )

    def test_modification_snapshot_workflow_refusee(self):
        document = self.deposer_texte()
        self.creer_fiche(document)
        self.agir("preparer", document)
        instance = WorkflowInstance.objects.get(document=document)

        self.assert_update_refuse(
            WorkflowInstance.objects.filter(pk=instance.pk),
            "L'instantane du workflow est protege",
            document_public_id_snapshot=uuid.uuid4(),
        )

    # --------------------------------------------------------
    # ACTEUR ET ROLE
    # --------------------------------------------------------

    @tag("jdoc_owner_privileged")
    def test_contexte_d_un_agent_juridique_ne_permet_pas_le_detachement(self):
        document = self.texte_publie()
        self.agir(
            "retirer",
            document,
            self.responsable,
            "Retrait préalable au test de rôle",
        )

        publication = Publication.objects.get(document=document)

        with transaction.atomic():
            self.creer_contexte_purge_simule(
                document,
                acteur=self.juriste,
            )

            self.assert_update_refuse(
                Publication.objects.filter(pk=publication.pk),
                "Detachement de publication refuse",
                document=None,
                version=None,
            )

            publication.refresh_from_db()
            self.assertEqual(publication.document_id, document.pk)