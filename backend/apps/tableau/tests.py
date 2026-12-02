from datetime import date

from apps.accounts import roles
from apps.ged.models import Document
from apps.juridique.models import TexteJuridique
from apps.recherche.tests import Fabrique
from apps.referentiels.models import (
    Autorite,
    NiveauConfidentialite,
    StatutJuridique,
    TypeDocument,
    TypeTexte,
)

URL = "/api/interne/tableau-de-bord/"


class TableauDeBordTests(Fabrique):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.juriste = cls.creer_utilisateur("juriste", roles.AGENT_JURIDIQUE, cls.service_a)
        cls.responsable = cls.creer_utilisateur(
            "responsable", roles.RESPONSABLE_JURIDIQUE, cls.service_a
        )
        cls.admin_sys = cls.creer_utilisateur("admin_sys", roles.ADMIN_SYSTEME)
        cls.admin_app = cls.creer_utilisateur("admin_app", roles.ADMIN_APPLICATIF)
        cls.sans_role = cls.creer_utilisateur("sans_role")

    def creer_texte(self, numero, statut):
        document = Document.objects.create(
            titre=f"Arrêté {numero}",
            type_document=TypeDocument.objects.get(code="texte_juridique"),
            service=self.service_a,
            proprietaire=self.juriste,
            niveau_confidentialite=NiveauConfidentialite.objects.get(code="public"),
            est_juridique=True,
        )
        return TexteJuridique.objects.create(
            document=document,
            type_texte=TypeTexte.objects.get(code="arrete"),
            numero=numero,
            annee=2026,
            titre_officiel=f"Arrêté {numero}",
            date_texte=date(2026, 1, 1),
            autorite=Autorite.objects.get(code="ministere_transports"),
            source="Journal officiel",
            statut=StatutJuridique.objects.get(code=statut),
            cree_par=self.juriste,
        )

    def donnees(self, utilisateur):
        self.client.force_authenticate(utilisateur)
        reponse = self.client.get(URL)
        self.assertEqual(reponse.status_code, 200)
        return reponse.data

    def test_acces_anonyme_refuse(self):
        self.assertIn(self.client.get(URL).status_code, (401, 403))

    def test_utilisateur_sans_role_n_a_aucune_section(self):
        self.assertEqual(self.donnees(self.sans_role)["sections"], {})

    def test_sections_selon_les_roles(self):
        attendu = {
            self.agent: {"ged"},
            self.juriste: {"juridique", "ged"},
            self.responsable: {"juridique", "ged"},
            self.admin_app: {"juridique"},
            self.admin_sys: {"technique"},
        }
        for utilisateur, sections in attendu.items():
            with self.subTest(utilisateur=utilisateur.username):
                self.assertEqual(set(self.donnees(utilisateur)["sections"]), sections)

    def test_indicateurs_juridiques(self):
        self.creer_texte("A", "en_vigueur")
        self.creer_texte("B", "en_vigueur")
        self.creer_texte("C", "abroge")
        self.creer_texte("D", "a_verifier")
        juridique = self.donnees(self.responsable)["sections"]["juridique"]
        self.assertEqual(juridique["total"], 4)
        self.assertEqual(juridique["en_vigueur"], 2)
        self.assertEqual(juridique["abroges"], 1)
        self.assertEqual(juridique["a_verifier"], 1)
        self.assertEqual(sum(l["nombre"] for l in juridique["par_statut"]), 4)
        self.assertEqual(len(juridique["recents"]), 4)
        self.assertEqual(juridique["recents"][0]["titre"], "Arrêté D")

    def test_indicateurs_publics_communs_aux_profils(self):
        agent = self.donnees(self.agent)["portail_public"]
        juriste = self.donnees(self.juriste)["portail_public"]
        responsable = self.donnees(self.responsable)["portail_public"]
        admin = self.donnees(self.admin_sys)["portail_public"]
        sans_role = self.donnees(self.sans_role)["portail_public"]

        self.assertEqual(agent, juriste)
        self.assertEqual(agent, responsable)
        self.assertEqual(agent, admin)
        self.assertEqual(agent, sans_role)

        self.assertEqual(
            set(agent),
            {"documents_publies", "textes_en_vigueur", "categories"},
        )
        self.assertTrue(
            all(type(valeur) is int and valeur >= 0 for valeur in agent.values())
        )

    def test_ged_respecte_le_perimetre(self):
        self.deposer("Document restreint", rang=4)  # déposé par l'agent du service A
        chez_agent = self.donnees(self.agent)["sections"]["ged"]
        self.assertEqual(chez_agent["documents"], 1)
        self.assertEqual([d["titre"] for d in chez_agent["recents"]], ["Document restreint"])
        chez_autre = self.donnees(self.autre)["sections"]["ged"]
        self.assertEqual(chez_autre["documents"], 0)
        self.assertEqual(chez_autre["recents"], [])

    def test_technique_compte_les_taches(self):
        self.deposer("Document")  # crée une tâche d'indexation en attente
        technique = self.donnees(self.admin_sys)["sections"]["technique"]
        self.assertEqual(technique["indexation"]["en_attente"], 1)
        self.assertEqual(technique["ocr"], {"en_attente": 0, "en_cours": 0, "echec": 0})
        self.assertEqual(technique["base_de_donnees"], "ok")

    def test_reponse_non_mise_en_cache(self):
        self.client.force_authenticate(self.agent)
        self.assertIn("no-store", self.client.get(URL)["Cache-Control"])
