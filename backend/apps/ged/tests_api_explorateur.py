from rest_framework.test import APIClient

from apps.accounts import roles, tests_policy
from apps.ged.models import Document, Dossier
from apps.referentiels.models import NiveauConfidentialite, TypeDocument


URL = "/api/documents/dossiers/explorateur/"


class DossierExplorateurAPITests(tests_policy.FabriqueTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.service_a = cls.creer_service("EXPA", "Service Explorateur A")
        cls.service_b = cls.creer_service("EXPB", "Service Explorateur B")

        cls.agent = cls.creer_utilisateur(
            "agent_explorateur_api",
            roles.AGENT_APMF,
            cls.service_a,
        )

        cls.niveau = NiveauConfidentialite.objects.get(code="interne")
        cls.type_document = TypeDocument.objects.get(code="note")

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(self.agent)

    def creer_dossier(self, nom, parent=None, service=None):
        return Dossier.objects.create(
            nom=nom,
            parent=parent,
            service=service or self.service_a,
            niveau_confidentialite=self.niveau,
            proprietaire=self.agent,
        )

    def creer_document(self, titre, dossier=None):
        return Document.objects.create(
            titre=titre,
            type_document=self.type_document,
            service=self.service_a,
            dossier=dossier,
            proprietaire=self.agent,
            niveau_confidentialite=self.niveau,
        )

    def test_racine_compte_les_documents_des_sous_dossiers(self):
        racine = self.creer_dossier("Lois")
        enfant = self.creer_dossier("Lois de finances", parent=racine)

        self.creer_document("Loi directement dans Lois", racine)
        self.creer_document("Loi dans le sous-dossier", enfant)
        self.creer_document("Document indépendant")

        reponse = self.client.get(URL)

        self.assertEqual(reponse.status_code, 200, reponse.data)

        dossier = next(
            item for item in reponse.data["dossiers"]
            if item["public_id"] == str(racine.public_id)
        )

        self.assertEqual(dossier["nombre_documents_directs"], 1)
        self.assertEqual(dossier["nombre_documents"], 2)
        self.assertEqual(dossier["nombre_sous_dossiers"], 1)

        titres_racine = [
            item["titre"] for item in reponse.data["documents"]
        ]
        self.assertEqual(titres_racine, ["Document indépendant"])

    def test_ouverture_dossier_et_sous_dossier_affiche_leur_contenu_direct(self):
        racine = self.creer_dossier("Archives")
        enfant = self.creer_dossier("Année 2026", parent=racine)

        self.creer_document("Document niveau racine", racine)
        self.creer_document("Document niveau enfant", enfant)

        reponse_racine = self.client.get(
            URL,
            {"dossier": str(racine.public_id)},
        )

        self.assertEqual(reponse_racine.status_code, 200, reponse_racine.data)
        self.assertEqual(
            [d["titre"] for d in reponse_racine.data["documents"]],
            ["Document niveau racine"],
        )
        self.assertEqual(
            [d["nom"] for d in reponse_racine.data["dossiers"]],
            ["Année 2026"],
        )
        self.assertEqual(len(reponse_racine.data["fil_ariane"]), 1)

        reponse_enfant = self.client.get(
            URL,
            {"dossier": str(enfant.public_id)},
        )

        self.assertEqual(reponse_enfant.status_code, 200, reponse_enfant.data)
        self.assertEqual(
            [d["titre"] for d in reponse_enfant.data["documents"]],
            ["Document niveau enfant"],
        )
        self.assertEqual(len(reponse_enfant.data["fil_ariane"]), 2)

    def test_dossier_d_un_autre_service_est_introuvable(self):
        dossier = self.creer_dossier(
            "Dossier autre service",
            service=self.service_b,
        )

        reponse = self.client.get(
            URL,
            {"dossier": str(dossier.public_id)},
        )

        self.assertEqual(reponse.status_code, 404)
