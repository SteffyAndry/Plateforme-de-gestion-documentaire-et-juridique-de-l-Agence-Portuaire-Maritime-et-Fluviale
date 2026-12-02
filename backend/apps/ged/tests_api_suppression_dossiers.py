from rest_framework.test import APIClient

from apps.accounts import roles, tests_policy
from apps.audit.models import AuditLog
from apps.ged.models import Dossier, DroitAcces, Version


class SuppressionLogiqueDossierAPITests(tests_policy.FabriqueTestCase):
    """Tests de la suppression logique d'un dossier GED."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.service = cls.creer_service(
            "SUPDOSS",
            "Service suppression dossiers",
        )
        cls.autre_service = cls.creer_service(
            "SUPDOS2",
            "Autre service suppression dossiers",
        )

        cls.responsable = cls.creer_utilisateur(
            "resp_supp_dossier",
            roles.RESPONSABLE_JURIDIQUE,
            cls.service,
        )
        cls.agent = cls.creer_utilisateur(
            "agent_supp_dossier",
            roles.AGENT_APMF,
            cls.service,
        )
        cls.beneficiaire = cls.creer_utilisateur(
            "benef_supp_dossier",
            roles.AGENT_APMF,
            cls.service,
        )
        cls.juriste = cls.creer_utilisateur(
            "juriste_supp_dossier",
            roles.AGENT_JURIDIQUE,
            cls.service,
        )
        cls.admin = cls.creer_utilisateur(
            "admin_supp_dossier",
            roles.ADMIN_SYSTEME,
            cls.service,
        )

        niveau = cls.niveaux[4]

        cls.ancetre = Dossier.objects.create(
            nom="Ancêtre conservé",
            service=cls.service,
            niveau_confidentialite=niveau,
            proprietaire=cls.agent,
        )

        cls.racine = Dossier.objects.create(
            nom="Dossier à supprimer",
            parent=cls.ancetre,
            service=cls.service,
            niveau_confidentialite=niveau,
            proprietaire=cls.agent,
        )

        cls.enfant = Dossier.objects.create(
            nom="Sous-dossier",
            parent=cls.racine,
            service=cls.service,
            niveau_confidentialite=niveau,
            proprietaire=cls.agent,
        )

        cls.petit_enfant = Dossier.objects.create(
            nom="Sous-dossier imbriqué",
            parent=cls.enfant,
            service=cls.service,
            niveau_confidentialite=niveau,
            proprietaire=cls.agent,
        )

        cls.dossier_autre_service = Dossier.objects.create(
            nom="Dossier hors périmètre",
            service=cls.autre_service,
            niveau_confidentialite=niveau,
            proprietaire=cls.agent,
        )

        cls.document_racine = cls.creer_document(
            "Document dans le dossier racine",
            4,
            cls.service,
            cls.agent,
            dossier=cls.racine,
        )

        cls.document_enfant = cls.creer_document(
            "Document dans le sous-dossier",
            4,
            cls.service,
            cls.agent,
            dossier=cls.enfant,
        )

        cls.document_petit_enfant = cls.creer_document(
            "Document dans le sous-dossier imbriqué",
            4,
            cls.service,
            cls.agent,
            dossier=cls.petit_enfant,
        )

        cls.version = cls.creer_version(
            cls.document_racine,
            cls.agent,
            Version.Statut.BROUILLON,
        )

        # Ce droit hérité est placé sur un ancêtre situé hors du
        # sous-arbre supprimé. Il doit rester valable après détachement.
        DroitAcces.objects.create(
            dossier=cls.ancetre,
            utilisateur=cls.beneficiaire,
            droit=DroitAcces.Droit.LECTURE,
            herite=True,
        )

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(self.responsable)

    def url(self, public_id=None):
        identifiant = public_id or self.racine.public_id
        return f"/api/documents/dossiers/{identifiant}/suppression/"

    def obtenir_apercu(self):
        reponse = self.client.get(self.url())
        self.assertEqual(reponse.status_code, 200, reponse.data)
        return reponse.data

    def test_apercu_indique_tous_les_sous_dossiers_et_documents(self):
        reponse = self.client.get(self.url())

        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(reponse.data["nom"], self.racine.nom)
        self.assertEqual(reponse.data["nombre_sous_dossiers"], 2)
        self.assertEqual(reponse.data["nombre_documents"], 3)
        self.assertEqual(len(reponse.data["empreinte"]), 64)

        self.racine.refresh_from_db()
        self.assertEqual(self.racine.etat, Dossier.Etat.ACTIF)

        self.assertEqual(
            self.document_racine.dossier_id,
            self.racine.pk,
        )

    def test_suppression_detache_et_conserve_documents_versions_et_droits(self):
        apercu = self.obtenir_apercu()

        reponse = self.client.delete(
            self.url(),
            {"empreinte": apercu["empreinte"]},
            format="json",
        )

        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(reponse.data["nombre_sous_dossiers"], 2)
        self.assertEqual(reponse.data["nombre_documents_conserves"], 3)

        for dossier in (self.racine, self.enfant, self.petit_enfant):
            dossier.refresh_from_db()
            self.assertEqual(
                dossier.etat,
                Dossier.Etat.SUPPRIME_LOGIQUE,
            )

        self.ancetre.refresh_from_db()
        self.assertEqual(self.ancetre.etat, Dossier.Etat.ACTIF)

        documents = (
            self.document_racine,
            self.document_enfant,
            self.document_petit_enfant,
        )

        for document in documents:
            document.refresh_from_db()
            self.assertIsNone(document.dossier_id)
            self.assertEqual(
                document.etat_cycle,
                document.EtatCycle.ACTIF,
            )

        self.version.refresh_from_db()
        self.assertEqual(
            self.version.document_id,
            self.document_racine.pk,
        )
        self.assertEqual(
            self.version.fichier_chemin,
            "test/fichier.pdf",
        )

        # Les droits hérités de l'ancêtre sont désormais directement
        # associés à chaque document conservé.
        for document in documents:
            droit = DroitAcces.objects.get(
                document=document,
                utilisateur=self.beneficiaire,
                droit=DroitAcces.Droit.LECTURE,
            )
            self.assertIsNone(droit.dossier_id)
            self.assertFalse(droit.herite)

        self.assertTrue(
            AuditLog.objects.filter(
                action=AuditLog.Action.SUPPRESSION_LOGIQUE,
                objet_type="ged.dossier",
                objet_id=str(self.racine.public_id),
            ).exists()
        )

    def test_agent_juriste_et_administrateur_ne_peuvent_pas_supprimer(self):
        for utilisateur in (self.agent, self.juriste, self.admin):
            with self.subTest(utilisateur=utilisateur.username):
                self.client.force_authenticate(utilisateur)

                apercu = self.client.get(self.url())
                self.assertEqual(apercu.status_code, 403, apercu.data)

                suppression = self.client.delete(
                    self.url(),
                    {"empreinte": "0" * 64},
                    format="json",
                )
                self.assertEqual(
                    suppression.status_code,
                    403,
                    suppression.data,
                )

        self.client.force_authenticate(self.responsable)

        self.racine.refresh_from_db()
        self.assertEqual(self.racine.etat, Dossier.Etat.ACTIF)

        self.assertEqual(
            self.document_racine.dossier_id,
            self.racine.pk,
        )

    def test_dossier_hors_perimetre_de_service_est_introuvable(self):
        reponse = self.client.get(
            self.url(self.dossier_autre_service.public_id)
        )

        self.assertEqual(reponse.status_code, 404)

        self.dossier_autre_service.refresh_from_db()
        self.assertEqual(
            self.dossier_autre_service.etat,
            Dossier.Etat.ACTIF,
        )

    def test_changement_de_contenu_invalide_lancienne_confirmation(self):
        apercu = self.obtenir_apercu()

        nouveau_document = self.creer_document(
            "Document ajouté après la prévisualisation",
            4,
            self.service,
            self.agent,
            dossier=self.enfant,
        )

        reponse = self.client.delete(
            self.url(),
            {"empreinte": apercu["empreinte"]},
            format="json",
        )

        self.assertEqual(reponse.status_code, 409, reponse.data)

        self.racine.refresh_from_db()
        self.enfant.refresh_from_db()

        self.assertEqual(self.racine.etat, Dossier.Etat.ACTIF)
        self.assertEqual(self.enfant.etat, Dossier.Etat.ACTIF)

        nouveau_document.refresh_from_db()
        self.assertEqual(nouveau_document.dossier_id, self.enfant.pk)
