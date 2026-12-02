from apps.ged.models import Document, Dossier
from apps.referentiels.models import Categorie

from .tests import Fabrique


class NavigationPubliqueTests(Fabrique):
    def categorie(self, code, parent=None):
        return Categorie.objects.create(code=code, libelle=code.upper(), parent=parent)

    def doc(self, titre, categorie=None, publie=True):
        version = self.deposer(titre, rang=1)
        if categorie is not None:
            Document.objects.filter(pk=version.document_id).update(categorie=categorie)
        if publie:
            self.publier(version)
        return version

    def ranger_dans_dossier(self, version, nom, parent=None):
        document = version.document
        dossier = Dossier.objects.create(
            nom=nom,
            parent=parent,
            service=document.service,
            niveau_confidentialite=document.niveau_confidentialite,
            proprietaire=document.proprietaire,
        )
        Document.objects.filter(pk=document.pk).update(dossier=dossier)
        return dossier

    def test_l_arbre_ne_compte_que_les_documents_publies(self):
        racine = self.categorie("nav-racine")
        fils = self.categorie("nav-fils", racine)
        self.categorie("nav-vide")
        self.doc("D1", fils)
        self.doc("D2", racine)
        self.doc("D3", fils, publie=False)  # jamais publié : ne compte pas
        reponse = self.client.get("/api/public/categories/")
        self.assertEqual(reponse.status_code, 200)
        par_code = {n["code"]: n for n in reponse.data}
        self.assertNotIn("nav-vide", par_code)
        self.assertEqual(par_code["nav-racine"]["nombre"], 2)
        self.assertEqual(par_code["nav-racine"]["enfants"][0]["code"], "nav-fils")
        self.assertEqual(par_code["nav-racine"]["enfants"][0]["nombre"], 1)

    def test_noeud_sans_information_interne(self):
        racine = self.categorie("nav-racine")
        self.doc("D1", racine)
        noeud = {n["code"]: n for n in self.client.get("/api/public/categories/").data}["nav-racine"]
        self.assertEqual(set(noeud), {"code", "libelle", "nombre", "enfants"})


    def test_explorateur_public_affiche_dossiers_sous_dossiers_et_documents(self):
        version_racine = self.deposer("Document racine", rang=1)
        racine = self.ranger_dans_dossier(version_racine, "Dossier racine")
        self.publier(version_racine)

        version_enfant = self.deposer("Document enfant", rang=1)
        enfant = self.ranger_dans_dossier(
            version_enfant, "Sous-dossier", parent=racine
        )
        self.publier(version_enfant)

        version_brouillon = self.deposer("Document brouillon", rang=1)
        self.ranger_dans_dossier(version_brouillon, "Dossier brouillon")

        version_sans_dossier = self.deposer("Document sans dossier", rang=1)
        self.publier(version_sans_dossier)

        reponse = self.client.get("/api/public/dossiers/")
        self.assertEqual(reponse.status_code, 200)

        dossiers = {d["nom"]: d for d in reponse.data["dossiers"]}
        self.assertIn("Dossier racine", dossiers)
        self.assertNotIn("Dossier brouillon", dossiers)
        self.assertEqual(dossiers["Dossier racine"]["nombre"], 2)
        self.assertEqual(
            [d["titre"] for d in reponse.data["documents"]],
            ["Document sans dossier"],
        )

        reponse_racine = self.client.get(
            "/api/public/dossiers/",
            {"dossier": str(racine.public_id)},
        )
        self.assertEqual(reponse_racine.status_code, 200)
        self.assertEqual(
            [d["nom"] for d in reponse_racine.data["dossiers"]],
            ["Sous-dossier"],
        )
        self.assertEqual(
            [d["titre"] for d in reponse_racine.data["documents"]],
            ["Document racine"],
        )

        reponse_enfant = self.client.get(
            "/api/public/dossiers/",
            {"dossier": str(enfant.public_id)},
        )
        self.assertEqual(reponse_enfant.status_code, 200)
        self.assertEqual(
            [d["nom"] for d in reponse_enfant.data["breadcrumbs"]],
            ["Dossier racine", "Sous-dossier"],
        )
        self.assertEqual(
            [d["titre"] for d in reponse_enfant.data["documents"]],
            ["Document enfant"],
        )

    def test_recherche_publique_dans_un_dossier_inclut_ses_descendants(self):
        version_racine = self.deposer("Texte racine", rang=1)
        racine = self.ranger_dans_dossier(
            version_racine, "Dossier recherche"
        )
        self.publier(version_racine)

        version_enfant = self.deposer("Texte enfant", rang=1)
        self.ranger_dans_dossier(
            version_enfant, "Dossier enfant recherche", parent=racine
        )
        self.publier(version_enfant)

        reponse = self.client.get(
            "/api/public/recherche/",
            {"dossier": str(racine.public_id)},
        )

        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["count"], 2)
        self.assertEqual(
            {d["titre"] for d in reponse.data["results"]},
            {"Texte racine", "Texte enfant"},
        )

    def test_recents_du_plus_recent_au_plus_ancien(self):
        self.doc("R1")
        self.doc("R2")
        reponse = self.client.get("/api/public/recents/")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual([r["titre"] for r in reponse.data], ["R2", "R1"])
        self.assertIn("date_publication", reponse.data[0])

    def test_recents_exclut_les_documents_non_publies(self):
        self.doc("Publie")
        self.doc("Brouillon", publie=False)
        titres = [r["titre"] for r in self.client.get("/api/public/recents/").data]
        self.assertEqual(titres, ["Publie"])

    def test_recents_taille(self):
        self.doc("R1")
        self.doc("R2")
        self.assertEqual(len(self.client.get("/api/public/recents/", {"taille": 1}).data), 1)
        for invalide in ("0", "51", "abc", "-1"):
            with self.subTest(taille=invalide):
                reponse = self.client.get("/api/public/recents/", {"taille": invalide})
                self.assertEqual(reponse.status_code, 400)
