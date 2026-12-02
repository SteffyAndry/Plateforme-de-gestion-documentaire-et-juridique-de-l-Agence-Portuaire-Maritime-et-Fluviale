from .tests_circuit import BaseCircuit

FICHE = {
    "type_texte": "arrete",
    "numero": "2026-200",
    "annee": 2026,
    "titre_officiel": "Arrêté de test par API",
    "date_texte": "2026-02-01",
    "autorite": "ministere_transports",
    "source": "Journal officiel",
    "statut": "en_vigueur",
}


class ApiCircuitTests(BaseCircuit):
    def url(self, document, suffixe=""):
        return f"/api/documents/{document.public_id}/{suffixe}"

    def test_acces_anonyme_refuse(self):
        document = self.deposer_texte()
        for suffixe in ("workflow/", "juridique/"):
            self.assertIn(self.client.get(self.url(document, suffixe)).status_code, (401, 403))
        reponse = self.client.post(self.url(document, "workflow/preparer/"), {}, format="json")
        self.assertIn(reponse.status_code, (401, 403))

    def test_etat_initial(self):
        document = self.deposer_texte()
        self.client.force_authenticate(self.juriste)
        reponse = self.client.get(self.url(document, "workflow/"))
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["etat"], "BROUILLON")
        self.assertEqual([a["code"] for a in reponse.data["actions"]], ["preparer"])
        self.assertEqual(len(reponse.data["etapes"]), 5)
        self.assertIn("no-store", reponse["Cache-Control"])

    def test_action_par_api_et_refus_d_un_agent_apmf(self):
        document = self.deposer_texte()
        self.client.force_authenticate(self.juriste)
        reponse = self.client.post(self.url(document, "workflow/preparer/"), {}, format="json")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["etat"], "PREPARATION")
        self.client.force_authenticate(self.agent)
        reponse = self.client.post(self.url(document, "workflow/preparer/"), {}, format="json")
        self.assertEqual(reponse.status_code, 403)

    def test_action_inconnue(self):
        document = self.deposer_texte()
        self.client.force_authenticate(self.juriste)
        reponse = self.client.post(self.url(document, "workflow/inconnue/"), {}, format="json")
        self.assertEqual(reponse.status_code, 404)

    def test_motif_obligatoire_via_api(self):
        document = self.texte_publie()
        self.client.force_authenticate(self.responsable)
        reponse = self.client.post(self.url(document, "workflow/retirer/"), {}, format="json")
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("motif", reponse.data["detail"].lower())
        reponse = self.client.post(
            self.url(document, "workflow/retirer/"), {"commentaire": "Erreur"}, format="json"
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["etat"], "RETIRE")

    def test_fiche_par_api(self):
        document = self.deposer_texte()
        self.client.force_authenticate(self.juriste)
        reponse = self.client.put(self.url(document, "juridique/"), FICHE, format="json")
        self.assertEqual(reponse.status_code, 200)
        self.assertTrue(reponse.data["existe"])
        self.assertTrue(reponse.data["modifiable"])
        lecture = self.client.get(self.url(document, "juridique/"))
        self.assertEqual(lecture.data["fiche"]["numero"], "2026-200")
        self.assertEqual(lecture.data["fiche"]["statut"], "en_vigueur")

    def test_fiche_refusee_a_l_agent_apmf(self):
        document = self.deposer_texte()
        self.client.force_authenticate(self.agent)
        reponse = self.client.put(self.url(document, "juridique/"), FICHE, format="json")
        self.assertEqual(reponse.status_code, 403)

    def test_code_de_referentiel_inconnu_refuse(self):
        document = self.deposer_texte()
        self.client.force_authenticate(self.juriste)
        reponse = self.client.put(
            self.url(document, "juridique/"), {**FICHE, "type_texte": "inconnu"}, format="json"
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("type_texte", reponse.data)

    def test_file_a_traiter(self):
        document = self.jusqu_a_validation()
        self.client.force_authenticate(self.responsable)
        reponse = self.client.get("/api/workflow/a-traiter/")
        self.assertEqual(reponse.status_code, 200)
        groupes = {g["code"]: g for g in reponse.data["groupes"]}
        self.assertEqual([e["public_id"] for e in groupes["validation"]["elements"]], [str(document.public_id)])
        self.assertTrue(groupes["validation"]["pour_moi"])
        self.client.force_authenticate(self.agent)
        self.assertEqual(self.client.get("/api/workflow/a-traiter/").data["groupes"], [])

    def test_referentiels_juridiques(self):
        self.client.force_authenticate(self.agent)
        donnees = self.client.get("/api/interne/referentiels/").data
        self.assertIn("arrete", [t["code"] for t in donnees["types_texte"]])
        self.assertTrue(donnees["autorites"])
        self.assertIn("autorise_publication", donnees["statuts_juridiques"][0])

    def test_code_automatique_et_stocke_pour_document_standard(self):
        document = self.deposer_standard()
        self.client.force_authenticate(self.agent)

        reponse = self.client.put(
            self.url(document, "juridique/"),
            {
                "type_texte": "arrete",
                "numero": "1500",
                "annee": 2026,
            },
            format="json",
        )

        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(
            reponse.data["fiche"]["code"],
            "ARR-1500-2026",
        )

        document.refresh_from_db()
        informations = document.metadonnees_ext["informations_complementaires"]

        self.assertEqual(informations["code"], "ARR-1500-2026")

    def test_api_standard_soumission_exige_enregistrement_complementaire(self):
        document = self.deposer_standard()
        self.client.force_authenticate(self.agent)

        preparer = self.client.post(
            self.url(document, "workflow/preparer/"),
            {},
            format="json",
        )
        self.assertEqual(preparer.status_code, 200, preparer.data)

        detail = self.client.get(self.url(document, "workflow/"))
        self.assertFalse(detail.data["fiche_complete"])

        soumission_refusee = self.client.post(
            self.url(document, "workflow/soumettre/"),
            {},
            format="json",
        )
        self.assertEqual(soumission_refusee.status_code, 400)
        self.assertIn("informations", soumission_refusee.data["detail"])

        fiche = self.client.put(
            self.url(document, "juridique/"),
            {"objet": "Informations complementaires enregistrees."},
            format="json",
        )
        self.assertEqual(fiche.status_code, 200, fiche.data)
        self.assertTrue(fiche.data["existe"])

        detail = self.client.get(self.url(document, "workflow/"))
        self.assertTrue(detail.data["fiche_complete"])

        soumission = self.client.post(
            self.url(document, "workflow/soumettre/"),
            {},
            format="json",
        )
        self.assertEqual(soumission.status_code, 200, soumission.data)
        self.assertEqual(soumission.data["etat"], "VALIDATION")

        self.client.force_authenticate(self.responsable)
        file_attente = self.client.get("/api/workflow/a-traiter/")
        self.assertEqual(file_attente.status_code, 200)

        groupes = {
            groupe["code"]: groupe
            for groupe in file_attente.data["groupes"]
        }
        self.assertIn(
            str(document.public_id),
            [
                element["public_id"]
                for element in groupes["validation"]["elements"]
            ],
        )

    def test_api_circuit_standard_et_informations_complementaires(self):
        from apps.juridique.models import TexteJuridique

        document = self.deposer_standard()
        self.client.force_authenticate(self.agent)

        etat = self.client.get(self.url(document, "workflow/"))
        self.assertEqual(etat.status_code, 200)
        self.assertFalse(etat.data["est_juridique"])
        self.assertEqual(len(etat.data["etapes"]), 4)
        self.assertEqual([a["code"] for a in etat.data["actions"]], ["preparer"])

        fiche = self.client.put(
            self.url(document, "juridique/"),
            {"objet": "Note complémentaire standard"},
            format="json",
        )
        self.assertEqual(fiche.status_code, 200)
        self.assertTrue(fiche.data["existe"])
        self.assertFalse(fiche.data["est_juridique"])
        self.assertEqual(fiche.data["fiche"]["objet"], "Note complémentaire standard")
        self.assertEqual(fiche.data["fiche"]["numero"], "")
        self.assertEqual(fiche.data["fiche"]["titre_officiel"], "")
        self.assertFalse(TexteJuridique.objects.filter(document=document).exists())

        preparer = self.client.post(self.url(document, "workflow/preparer/"), {}, format="json")
        self.assertEqual(preparer.status_code, 200)
        soumettre = self.client.post(self.url(document, "workflow/soumettre/"), {}, format="json")
        self.assertEqual(soumettre.status_code, 200)
        self.assertEqual(soumettre.data["etat"], "VALIDATION")

        self.client.force_authenticate(self.responsable)
        valider = self.client.post(self.url(document, "workflow/valider/"), {}, format="json")
        self.assertEqual(valider.status_code, 200)
        publier = self.client.post(self.url(document, "workflow/publier/"), {}, format="json")
        self.assertEqual(publier.status_code, 200)
        self.assertEqual(publier.data["etat"], "PUBLIE")
