from apps.juridique.models import RelationJuridique
from apps.referentiels.models import TypeRelation
from apps.workflow.tests_circuit import BaseCircuit


class RelationsApiTests(BaseCircuit):
    def url(self, document, suffixe=""):
        return f"/api/documents/{document.public_id}/relations/{suffixe}"

    def deux_textes(self):
        a = self.deposer_texte("Arrêté A")
        self.creer_fiche(a, numero="2026-101")
        b = self.deposer_texte("Arrêté B")
        self.creer_fiche(b, numero="2026-102")
        return a, b

    def publier_texte(self, titre, numero):
        document = self.deposer_texte(titre)
        self.creer_fiche(document, numero=numero)
        self.avancer(document, "preparer", "soumettre", "verifier")
        self.agir("valider", document, self.responsable)
        self.agir("publier", document, self.responsable)
        return document

    def creer(self, source, cible, code="modifie", utilisateur=None):
        self.client.force_authenticate(utilisateur or self.juriste)
        return self.client.post(
            self.url(source), {"type_relation": code, "cible": str(cible.public_id)}, format="json"
        )

    def test_acces_anonyme_refuse(self):
        a, b = self.deux_textes()
        self.assertIn(self.client.get(self.url(a)).status_code, (401, 403))
        reponse = self.client.post(
            self.url(a), {"type_relation": "modifie", "cible": str(b.public_id)}, format="json"
        )
        self.assertIn(reponse.status_code, (401, 403))

    def test_creation_par_un_agent_juridique_en_attente_de_validation(self):
        a, b = self.deux_textes()
        reponse = self.creer(a, b)
        self.assertEqual(reponse.status_code, 201)
        ligne = reponse.data["relations"][0]
        self.assertFalse(ligne["validee"])
        self.assertFalse(ligne["peut_valider"])
        self.assertTrue(ligne["peut_supprimer"])
        relation = RelationJuridique.objects.get()
        self.assertEqual(relation.texte_source.document, a)
        self.assertEqual(relation.texte_cible.document, b)
        self.assertEqual(relation.type_relation.code, "modifie")

    def test_une_relation_demandee_dans_le_sens_inverse_est_retournee(self):
        a, b = self.deux_textes()
        self.assertEqual(self.creer(a, b, "est_modifie_par").status_code, 201)
        relation = RelationJuridique.objects.get()
        self.assertEqual(relation.texte_source.document, b)
        self.assertEqual(relation.texte_cible.document, a)
        self.assertEqual(relation.type_relation.code, "modifie")

    def test_la_fiche_de_la_cible_affiche_le_libelle_inverse(self):
        a, b = self.deux_textes()
        self.creer(a, b, "modifie")
        reponse = self.client.get(self.url(b))
        ligne = reponse.data["relations"][0]
        self.assertEqual(ligne["sens"], "entrante")
        self.assertEqual(ligne["relation"], TypeRelation.objects.get(code="est_modifie_par").libelle)
        self.assertEqual(ligne["autre"]["public_id"], str(a.public_id))

    def test_seul_le_responsable_valide(self):
        a, b = self.deux_textes()
        identifiant = self.creer(a, b).data["relations"][0]["id"]
        self.client.force_authenticate(self.juriste)
        refus = self.client.post(self.url(a, f"{identifiant}/valider/"), {}, format="json")
        self.assertEqual(refus.status_code, 403)
        self.client.force_authenticate(self.responsable)
        reponse = self.client.post(self.url(a, f"{identifiant}/valider/"), {}, format="json")
        self.assertEqual(reponse.status_code, 200)
        self.assertTrue(reponse.data["relations"][0]["validee"])
        relation = RelationJuridique.objects.get()
        self.assertEqual(relation.valide_par, self.responsable)
        self.assertIsNotNone(relation.date_validation)
        double = self.client.post(self.url(a, f"{identifiant}/valider/"), {}, format="json")
        self.assertEqual(double.status_code, 400)

    def test_la_relation_du_responsable_est_validee_d_emblee(self):
        a, b = self.deux_textes()
        reponse = self.creer(a, b, utilisateur=self.responsable)
        self.assertEqual(reponse.status_code, 201)
        self.assertTrue(reponse.data["relations"][0]["validee"])

    def test_relations_refusees(self):
        a, b = self.deux_textes()
        self.assertEqual(self.creer(a, b).status_code, 201)
        cas = {
            "lui-même": {"type_relation": "modifie", "cible": str(a.public_id)},
            "doublon": {"type_relation": "modifie", "cible": str(b.public_id)},
            "type inconnu": {"type_relation": "inconnu", "cible": str(b.public_id)},
            "cible inconnue": {
                "type_relation": "abroge",
                "cible": "00000000-0000-4000-8000-000000000000",
            },
        }
        self.client.force_authenticate(self.juriste)
        for nom, charge in cas.items():
            with self.subTest(cas=nom):
                reponse = self.client.post(self.url(a), charge, format="json")
                self.assertEqual(reponse.status_code, 400)
        self.assertEqual(RelationJuridique.objects.count(), 1)

    def test_cible_sans_fiche_juridique_refusee(self):
        a, _ = self.deux_textes()
        sans_fiche = self.deposer_texte("Texte sans fiche")
        reponse = self.creer(a, sans_fiche)
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("fiche juridique", reponse.data["detail"])

    def test_un_agent_apmf_n_a_aucun_acces(self):
        a, b = self.deux_textes()
        self.client.force_authenticate(self.agent)
        self.assertEqual(self.client.get(self.url(a)).status_code, 403)  # texte non publié
        reponse = self.client.post(
            self.url(a), {"type_relation": "modifie", "cible": str(b.public_id)}, format="json"
        )
        self.assertEqual(reponse.status_code, 403)
        self.assertEqual(RelationJuridique.objects.count(), 0)

    def test_suppression_d_une_relation_en_attente_seulement(self):
        a, b = self.deux_textes()
        identifiant = self.creer(a, b).data["relations"][0]["id"]
        self.client.force_authenticate(self.juriste)
        self.assertEqual(self.client.delete(self.url(a, f"{identifiant}/")).status_code, 204)
        self.assertEqual(RelationJuridique.objects.count(), 0)

        identifiant = self.creer(a, b, utilisateur=self.responsable).data["relations"][0]["id"]
        self.client.force_authenticate(self.responsable)
        reponse = self.client.delete(self.url(a, f"{identifiant}/"))
        self.assertEqual(reponse.status_code, 400)
        self.assertEqual(RelationJuridique.objects.count(), 1)

    def test_recherche_du_texte_a_relier(self):
        a, b = self.deux_textes()
        self.client.force_authenticate(self.juriste)
        reponse = self.client.get(
            "/api/juridique/textes/", {"q": "2026-10", "exclure": str(a.public_id)}
        )
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual([t["public_id"] for t in reponse.data["textes"]], [str(b.public_id)])
        court = self.client.get("/api/juridique/textes/", {"q": "2"})
        self.assertEqual(court.data["textes"], [])
        self.client.force_authenticate(self.agent)
        self.assertEqual(self.client.get("/api/juridique/textes/", {"q": "2026-10"}).status_code, 403)

    def test_la_relation_n_apparait_au_public_qu_apres_validation(self):
        a = self.publier_texte("Arrêté A", "2026-101")
        b = self.publier_texte("Arrêté B", "2026-102")
        identifiant = self.creer(a, b).data["relations"][0]["id"]
        self.client.force_authenticate(None)
        public = self.client.get(f"/api/public/documents/{a.public_id}/")
        self.assertEqual(public.data["texte_juridique"]["relations"], [])

        self.client.force_authenticate(self.responsable)
        self.client.post(self.url(a, f"{identifiant}/valider/"), {}, format="json")
        self.client.force_authenticate(None)
        public = self.client.get(f"/api/public/documents/{a.public_id}/")
        self.assertEqual(len(public.data["texte_juridique"]["relations"]), 1)
