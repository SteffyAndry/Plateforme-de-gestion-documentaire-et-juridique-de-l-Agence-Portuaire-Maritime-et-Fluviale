import uuid

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import roles, tests_policy
from apps.ged import services
from apps.ged.models import Document, Version
from apps.ged.tests_depot import StockageTemporaire, televerse
from apps.indexation import traitement
from apps.indexation.tests_traitement import pdf_avec_texte
from apps.publication.models import Publication

URL_INTERNE = "/api/recherche/"
URL_PUBLIQUE = "/api/public/recherche/"


class Fabrique(StockageTemporaire, tests_policy.FabriqueTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.service_a = cls.creer_service("SA", "Service A")
        cls.service_b = cls.creer_service("SB", "Service B")
        cls.agent = cls.creer_utilisateur("agent", roles.AGENT_APMF, cls.service_a)
        cls.autre = cls.creer_utilisateur("autre", roles.AGENT_APMF, cls.service_b)

    def setUp(self):
        super().setUp()
        cache.clear()
        self.client = APIClient()

    def deposer(self, titre, texte=None, rang=2):
        return services.deposer_document(
            auteur=self.agent,
            fichier=televerse("doc.pdf", pdf_avec_texte(texte or f"Contenu {uuid.uuid4().hex}")),
            champs={
                "titre": titre,
                "type_document": self.type_doc,
                "service": self.service_a,
                "niveau_confidentialite": self.niveaux[rang],
            },
        )

    def indexer(self):
        traitement.traiter_en_attente(limite=100)

    def publier(self, version):
        """Valide la version (comme le fait le workflow), puis la publie."""
        Version.objects.filter(pk=version.pk).update(
            statut="VALIDEE", date_validation=timezone.now(), validateur=self.agent
        )
        version.refresh_from_db()
        return Publication.objects.create(
            document=version.document, version=version, publie_par=self.agent
        )

    def titres(self, reponse):
        return {r["titre"] for r in reponse.data["results"]}


class RechercheInterneTests(Fabrique):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.agent)

    def test_recherche_par_titre(self):
        self.deposer("Convention portuaire")
        self.deposer("Note de service")
        reponse = self.client.get(URL_INTERNE, {"q": "convention"})
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(self.titres(reponse), {"Convention portuaire"})

    def test_recherche_sans_accent(self):
        self.deposer("Décret relatif au port")
        reponse = self.client.get(URL_INTERNE, {"q": "decret"})
        self.assertEqual(self.titres(reponse), {"Décret relatif au port"})

    def test_recherche_dans_le_contenu_avec_extrait(self):
        self.deposer("Note quelconque", texte="Decret relatif au port de Toamasina")
        self.deposer("Autre note")
        self.indexer()
        reponse = self.client.get(URL_INTERNE, {"q": "Toamasina"})
        self.assertEqual(self.titres(reponse), {"Note quelconque"})
        self.assertIn("Toamasina", reponse.data["results"][0]["extrait"])

    def test_recherche_par_reference(self):
        version = self.deposer("Arrete numero un")
        Document.objects.filter(pk=version.document_id).update(reference="ARR-2026-017")
        reponse = self.client.get(URL_INTERNE, {"q": "2026-017"})
        self.assertEqual(self.titres(reponse), {"Arrete numero un"})

    def test_recherche_par_code_complet_et_partiel(self):
        version = self.deposer("Document avec code")
        Document.objects.filter(pk=version.document_id).update(
            metadonnees_ext={
                "informations_complementaires": {
                    "code": "ARR-1500-2026",
                }
            }
        )

        complet = self.client.get(
            URL_INTERNE,
            {"q": "ARR-1500-2026"},
        )
        self.assertEqual(complet.status_code, 200)
        self.assertEqual(self.titres(complet), {"Document avec code"})
        self.assertEqual(
            complet.data["results"][0]["code"],
            "ARR-1500-2026",
        )

        partiel = self.client.get(
            URL_INTERNE,
            {"q": "ARR-1500"},
        )
        self.assertEqual(self.titres(partiel), {"Document avec code"})

    def test_un_document_restreint_reste_invisible(self):
        self.deposer("Dossier restreint", rang=4)
        self.deposer("Note interne", rang=2)
        reponse = self.client.get(URL_INTERNE, {"q": "restreint"})
        self.assertEqual(self.titres(reponse), {"Dossier restreint"})
        self.client.force_authenticate(self.autre)
        self.assertEqual(self.titres(self.client.get(URL_INTERNE, {"q": "restreint"})), set())
        self.assertEqual(self.titres(self.client.get(URL_INTERNE, {"q": "interne"})), {"Note interne"})

    def test_filtre_service(self):
        self.deposer("Rapport annuel")
        reponse = self.client.get(URL_INTERNE, {"q": "rapport", "service": "SA"})
        self.assertEqual(self.titres(reponse), {"Rapport annuel"})
        reponse = self.client.get(URL_INTERNE, {"q": "rapport", "service": "SB"})
        self.assertEqual(self.titres(reponse), set())

    def test_pagination_et_tri(self):
        self.deposer("Rapport B")
        self.deposer("Rapport A")
        reponse = self.client.get(URL_INTERNE, {"q": "rapport", "taille": 1, "tri": "titre"})
        self.assertEqual(reponse.data["count"], 2)
        self.assertEqual([r["titre"] for r in reponse.data["results"]], ["Rapport A"])

    def test_parametres_invalides(self):
        for parametres in (
            {"date_debut": "2026-05-01", "date_fin": "2026-01-01"},
            {"annee": "abc"},
            {"tri": "nimporte"},
            {"date": "pas-une-date"},
        ):
            with self.subTest(parametres=parametres):
                self.assertEqual(self.client.get(URL_INTERNE, parametres).status_code, 400)

    def test_acces_anonyme_refuse(self):
        self.client.force_authenticate(None)
        self.assertIn(self.client.get(URL_INTERNE, {"q": "x"}).status_code, (401, 403))


class RecherchePubliqueTests(Fabrique):
    def test_seuls_les_documents_publies_apparaissent(self):
        self.publier(self.deposer("Guide public publie", rang=1))
        self.deposer("Guide public brouillon", rang=1)  # niveau public mais jamais publié
        reponse = self.client.get(URL_PUBLIQUE, {"q": "guide"})
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(self.titres(reponse), {"Guide public publie"})

    def test_recherche_publique_par_code(self):
        version = self.deposer("Document public avec code", rang=1)
        self.publier(version)

        Document.objects.filter(pk=version.document_id).update(
            metadonnees_ext={
                "informations_complementaires": {
                    "code": "ARR-1500-2026",
                }
            }
        )

        reponse = self.client.get(
            URL_PUBLIQUE,
            {"q": "ARR-1500-2026"},
        )

        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(
            self.titres(reponse),
            {"Document public avec code"},
        )
        self.assertEqual(
            reponse.data["results"][0]["code"],
            "ARR-1500-2026",
        )

    def test_un_document_retire_disparait(self):
        version = self.deposer("Guide public publie", rang=1)
        publication = self.publier(version)
        self.assertEqual(self.titres(self.client.get(URL_PUBLIQUE, {"q": "guide"})), {"Guide public publie"})
        Publication.objects.filter(pk=publication.pk).update(
            etat=Publication.Etat.SUSPENDU,
            retire_par=self.agent,
            date_retrait=timezone.now(),
            motif_retrait="Retrait de test",
        )
        self.assertEqual(self.titres(self.client.get(URL_PUBLIQUE, {"q": "guide"})), set())

    def test_recherche_dans_le_contenu_publie(self):
        self.publier(
            self.deposer("Note publique", texte="Decret relatif au port de Toamasina", rang=1)
        )
        self.indexer()
        reponse = self.client.get(URL_PUBLIQUE, {"q": "Toamasina"})
        self.assertEqual(self.titres(reponse), {"Note publique"})
        self.assertIn("Toamasina", reponse.data["results"][0]["extrait"])

    def test_aucune_information_interne_n_est_exposee(self):
        self.publier(self.deposer("Guide public publie", rang=1))
        resultat = self.client.get(URL_PUBLIQUE, {"q": "guide"}).data["results"][0]
        for champ in ("service", "niveau_confidentialite", "url"):
            self.assertNotIn(champ, resultat)

    def test_les_criteres_internes_sont_ignores(self):
        self.publier(self.deposer("Guide public publie", rang=1))
        reponse = self.client.get(URL_PUBLIQUE, {"q": "guide", "service": "ZZ", "niveau": "RESTREINT"})
        self.assertEqual(self.titres(reponse), {"Guide public publie"})

    def test_parametres_invalides(self):
        self.assertEqual(self.client.get(URL_PUBLIQUE, {"annee": "abc"}).status_code, 400)



    def test_un_document_dont_le_niveau_est_releve_disparait(self):
        version = self.deposer("Guide public publie", rang=1)
        self.publier(version)
        reponse = self.client.get(URL_PUBLIQUE, {"q": "guide"})
        self.assertEqual(self.titres(reponse), {"Guide public publie"})
        Document.objects.filter(pk=version.document_id).update(
            niveau_confidentialite=self.niveaux[2]
        )
        reponse = self.client.get(URL_PUBLIQUE, {"q": "guide"})
        self.assertEqual(self.titres(reponse), set())
