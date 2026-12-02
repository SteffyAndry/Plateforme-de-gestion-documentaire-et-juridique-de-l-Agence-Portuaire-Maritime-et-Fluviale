from apps.audit.models import AuditLog
from apps.ged import services as ged_services
from apps.ged.models import Document
from apps.ged.tests_depot import televerse
from apps.indexation.models import ContenuIndexe, TraitementFichier
from apps.indexation.tests_traitement import pdf_avec_texte
from apps.juridique import services as juridique_services
from apps.referentiels.models import (
    NiveauConfidentialite,
    StatutJuridique,
    TypeDocument,
    TypeRelation,
)
from apps.workflow.tests_circuit import BaseCircuit

URL = "/api/qualite/"
Ocr = ContenuIndexe.OcrStatut


class QualiteTests(BaseCircuit):
    def texte(self, titre, numero, **extra):
        document = self.deposer_texte(titre)
        self.creer_fiche(document, numero=numero, **extra)
        return document

    def version(self, document):
        return Document.objects.get(pk=document.pk).version_courante

    def synthese(self, utilisateur=None):
        self.client.force_authenticate(utilisateur or self.juriste)
        reponse = self.client.get(URL)
        self.assertEqual(reponse.status_code, 200)
        return reponse.data

    def compteurs(self, utilisateur=None):
        return {a["code"]: a["nombre"] for a in self.synthese(utilisateur)["anomalies"]}

    def indicateur(self, code):
        return {i["code"]: i for i in self.synthese()["indicateurs"]}[code]

    def lignes(self, code):
        self.client.force_authenticate(self.juriste)
        reponse = self.client.get(f"{URL}{code}/")
        self.assertEqual(reponse.status_code, 200)
        return reponse.data["results"]

    def deposer_fichier(self, titre, contenu):
        version = ged_services.deposer_document(
            auteur=self.juriste,
            fichier=televerse("doc.pdf", contenu),
            champs={
                "titre": titre,
                "type_document": TypeDocument.objects.get(code="texte_juridique"),
                "service": self.service_a,
                "niveau_confidentialite": NiveauConfidentialite.objects.get(code="public"),
                "est_juridique": True,
            },
        )
        return version.document

    def test_acces_reserve_au_service_juridique(self):
        for chemin in ("", "sans_source/"):
            self.assertIn(self.client.get(URL + chemin).status_code, (401, 403))
        self.client.force_authenticate(self.agent)
        for chemin in ("", "sans_source/"):
            self.assertEqual(self.client.get(URL + chemin).status_code, 403)
        self.assertTrue(
            AuditLog.objects.filter(
                action=AuditLog.Action.REFUS_ACCES, objet_type="qualite.corpus", username_snapshot="agent"
            ).exists()
        )
        self.assertEqual(self.synthese(self.responsable)["total_textes"], 0)

    def test_anomalie_inconnue_et_pas_de_cache(self):
        self.client.force_authenticate(self.juriste)
        self.assertEqual(self.client.get(URL + "inconnue/").status_code, 404)
        self.assertIn("no-store", self.client.get(URL)["Cache-Control"])

    def test_anomalies_de_renseignement_et_indicateurs(self):
        self.texte("Texte A", "2026-201", reference_publication="JO 1")
        self.texte("Texte B", "2026-202", source="", date_texte=None, statut=None)
        self.texte("Texte C", "2026-203", statut=StatutJuridique.objects.get(code="a_verifier"))
        self.deposer_texte("Texte D")  # sans fiche
        self.deposer("Note interne")  # hors du corpus juridique

        donnees = self.synthese()
        self.assertEqual(donnees["total_textes"], 4)
        comptes = {a["code"]: a["nombre"] for a in donnees["anomalies"]}
        self.assertEqual(comptes["sans_fiche"], 1)
        self.assertEqual(comptes["sans_source"], 1)
        self.assertEqual(comptes["sans_date"], 1)
        self.assertEqual(comptes["sans_reference"], 2)
        self.assertEqual(comptes["statut_inconnu"], 1)
        self.assertEqual(comptes["a_verifier"], 1)
        self.assertEqual(comptes["non_valides"], 4)
        for code in ("doublons", "illisibles", "ocr_faible", "relations_en_attente"):
            self.assertEqual(comptes[code], 0, code)

        indicateurs = {i["code"]: i for i in donnees["indicateurs"]}
        self.assertEqual(indicateurs["metadonnees"]["valeur"], 50.0)
        self.assertEqual((indicateurs["metadonnees"]["numerateur"], indicateurs["metadonnees"]["denominateur"]), (2, 4))
        self.assertEqual(indicateurs["valides"]["valeur"], 0.0)
        self.assertEqual(indicateurs["doublons"]["valeur"], 0.0)
        self.assertIsNone(indicateurs["ocr"]["valeur"])  # aucun document numérisé

    def test_liste_d_une_anomalie(self):
        self.texte("Texte A", "2026-201")
        self.texte("Texte B", "2026-202", source="")
        lignes = self.lignes("sans_source")
        self.assertEqual([l["titre"] for l in lignes], ["Texte B"])
        self.assertEqual(lignes[0]["numero"], "2026-202")
        self.assertEqual(self.lignes("non_valides")[0]["detail"].split(" : ")[0], "Version courante")

    def test_doublons_par_empreinte(self):
        contenu = pdf_avec_texte("Meme contenu")
        self.deposer_fichier("Copie 1", contenu)
        self.deposer_fichier("Copie 2", contenu)
        self.texte("Unique", "2026-210")
        self.assertEqual(self.compteurs()["doublons"], 2)
        lignes = {l["titre"]: l for l in self.lignes("doublons")}
        self.assertEqual(set(lignes), {"Copie 1", "Copie 2"})
        self.assertIn("Copie 2", lignes["Copie 1"]["detail"])
        self.assertEqual(self.indicateur("doublons")["valeur"], 66.7)

    def test_ocr_de_mauvaise_qualite_et_documents_illisibles(self):
        faible = self.texte("Scan faible", "2026-220")
        bon = self.texte("Scan bon", "2026-221")
        casse = self.texte("Scan casse", "2026-222")
        ContenuIndexe.objects.create(version=self.version(faible), ocr_statut=Ocr.OK, ocr_qualite=42.5)
        ContenuIndexe.objects.create(version=self.version(bon), ocr_statut=Ocr.OK, ocr_qualite=91)
        ContenuIndexe.objects.create(version=self.version(casse), ocr_statut=Ocr.ECHEC)
        TraitementFichier.objects.create(
            version=self.version(casse),
            type=TraitementFichier.Type.OCR,
            statut=TraitementFichier.Statut.ECHEC,
            erreur="Image illisible",
        )
        comptes = self.compteurs()
        self.assertEqual(comptes["ocr_faible"], 1)
        self.assertEqual(comptes["illisibles"], 1)
        faibles = self.lignes("ocr_faible")
        self.assertEqual([l["titre"] for l in faibles], ["Scan faible"])
        self.assertIn("42,5", faibles[0]["detail"])
        self.assertIn("Image illisible", self.lignes("illisibles")[0]["detail"])
        self.assertEqual(self.indicateur("ocr")["valeur"], 66.7)  # 2 réussis sur 3 numérisés

    def test_relations_en_attente_de_validation(self):
        a = self.texte("Texte A", "2026-230")
        b = self.texte("Texte B", "2026-231")
        self.texte("Texte C", "2026-232")
        relation = juridique_services.creer_relation(
            document=a,
            utilisateur=self.juriste,
            type_relation=TypeRelation.objects.get(code="modifie"),
            cible_document=b,
        )
        self.assertEqual(self.compteurs()["relations_en_attente"], 2)
        self.assertIn("1 relation en attente", self.lignes("relations_en_attente")[0]["detail"])
        juridique_services.valider_relation(relation, a, self.responsable)
        self.assertEqual(self.compteurs()["relations_en_attente"], 0)
