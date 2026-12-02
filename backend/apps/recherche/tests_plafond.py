from django.test import override_settings

from .tests import URL_INTERNE, Fabrique


@override_settings(JDOC_RECHERCHE_PLAFOND_PERTINENCE=2)
class PlafondPertinenceTests(Fabrique):
    """Le plafond ne borne que le calcul du classement sur le contenu, jamais les résultats."""

    MOT = "plafondtest"
    NOMBRE_CONTENU = 6

    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.agent)
        # Document le plus ancien : trouvé par son titre seulement (hors plafond : il n'est pas
        # parmi les 2 correspondances les plus récentes).
        self.titre_fort = f"Convention {self.MOT}"
        self.deposer(self.titre_fort, texte="Texte sans rapport avec le mot recherché.")
        # Documents plus récents : trouvés par leur contenu seulement.
        self.titres_contenu = set()
        for i in range(self.NOMBRE_CONTENU):
            titre = f"Piece numero {i}"
            self.deposer(titre, texte=f"Le {self.MOT} est applicable, piece {i}.")
            self.titres_contenu.add(titre)
        self.indexer()
        self.total = self.NOMBRE_CONTENU + 1
        self.attendus = self.titres_contenu | {self.titre_fort}

    def test_tous_les_resultats_sont_renvoyes(self):
        reponse = self.client.get(URL_INTERNE, {"q": self.MOT, "taille": 50})
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["count"], self.total)
        self.assertEqual(self.titres(reponse), self.attendus)

    def test_pagination_sans_doublon_ni_perte(self):
        vus = []
        for page in (1, 2, 3, 4):
            reponse = self.client.get(URL_INTERNE, {"q": self.MOT, "taille": 2, "page": page})
            self.assertEqual(reponse.status_code, 200)
            vus.extend(r["titre"] for r in reponse.data["results"])
        self.assertEqual(len(vus), self.total)
        self.assertEqual(set(vus), self.attendus)

    def test_correspondance_sur_le_titre_reste_classee_en_premier(self):
        reponse = self.client.get(URL_INTERNE, {"q": self.MOT, "taille": 50})
        self.assertEqual(reponse.data["results"][0]["titre"], self.titre_fort)