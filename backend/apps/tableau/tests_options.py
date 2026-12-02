from apps.accounts import roles
from apps.recherche.tests import Fabrique
from apps.referentiels.models import TypeDocument

URL = "/api/interne/options-depot/"


class OptionsDepotTests(Fabrique):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.juriste = cls.creer_utilisateur("juriste", roles.AGENT_JURIDIQUE, cls.service_a)
        cls.admin_sys = cls.creer_utilisateur("admin_sys", roles.ADMIN_SYSTEME)
        cls.sans_role = cls.creer_utilisateur("sans_role")

    def donnees(self, utilisateur):
        self.client.force_authenticate(utilisateur)
        reponse = self.client.get(URL)
        self.assertEqual(reponse.status_code, 200)
        return reponse.data

    def test_acces_anonyme_refuse(self):
        self.assertIn(self.client.get(URL).status_code, (401, 403))

    def test_droits_de_depot_selon_le_role(self):
        attendu = {
            self.agent: (True, False),
            self.juriste: (True, True),
            self.admin_sys: (False, False),
            self.sans_role: (False, False),
        }
        for utilisateur, (depot, juridique) in attendu.items():
            with self.subTest(utilisateur=utilisateur.username):
                donnees = self.donnees(utilisateur)
                self.assertEqual(donnees["peut_deposer"], depot)
                self.assertEqual(donnees["peut_deposer_juridique"], juridique)

    def test_services_limites_au_perimetre(self):
        chez_agent = self.donnees(self.agent)
        self.assertEqual({s["code"] for s in chez_agent["services"]}, {"SA"})
        self.assertEqual(chez_agent["service_defaut"], "SA")
        chez_autre = self.donnees(self.autre)
        self.assertEqual({s["code"] for s in chez_autre["services"]}, {"SB"})

    def test_extensions_et_taille_maximale(self):
        donnees = self.donnees(self.agent)
        self.assertIn(".pdf", donnees["extensions"])
        self.assertNotIn(".exe", donnees["extensions"])
        self.assertGreater(donnees["taille_max_octets"], 0)

    def test_referentiels_inactifs_exclus(self):
        TypeDocument.objects.create(code="inactif_test", libelle="Inactif", actif=False)
        codes = {t["code"] for t in self.donnees(self.agent)["types_document"]}
        self.assertNotIn("inactif_test", codes)
        self.assertIn("note", codes)

    def test_niveaux_tries_par_rang(self):
        rangs = [n["rang"] for n in self.donnees(self.agent)["niveaux"]]
        self.assertGreaterEqual(len(rangs), 4)
        self.assertEqual(rangs, sorted(rangs))
