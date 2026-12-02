from apps.notifications import services
from apps.notifications.models import Notification
from apps.workflow.tests_circuit import BaseCircuit

T = Notification.Type
URL = "/api/notifications/"


class ApiNotificationsTests(BaseCircuit):
    def creer(self, utilisateur, message="Message", objet=None):
        return services.notifier(utilisateur, T.DOCUMENT_A_VALIDER, message, objet=objet)

    def test_acces_anonyme_refuse(self):
        for chemin in (URL, URL + "compteur/"):
            self.assertIn(self.client.get(chemin).status_code, (401, 403))
        self.assertIn(self.client.post(URL + "tout-lire/", {}, format="json").status_code, (401, 403))

    def test_la_liste_est_limitee_a_l_utilisateur(self):
        self.creer(self.juriste, "A")
        self.creer(self.juriste, "B")
        self.creer(self.responsable, "C")
        self.client.force_authenticate(self.juriste)
        reponse = self.client.get(URL)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["count"], 2)
        self.assertEqual({n["message"] for n in reponse.data["results"]}, {"A", "B"})
        self.assertIn("no-store", reponse["Cache-Control"])

    def test_compteur_et_filtre_des_non_lues(self):
        self.creer(self.juriste, "A")
        lue = self.creer(self.juriste, "B")
        services.marquer_comme_lue(lue)
        self.client.force_authenticate(self.juriste)
        self.assertEqual(self.client.get(URL + "compteur/").data["non_lues"], 1)
        reponse = self.client.get(URL, {"lue": "false"})
        self.assertEqual([n["message"] for n in reponse.data["results"]], ["A"])

    def test_marquer_comme_lue(self):
        notification = self.creer(self.juriste, "A")
        self.client.force_authenticate(self.juriste)
        reponse = self.client.post(f"{URL}{notification.pk}/lue/", {}, format="json")
        self.assertEqual(reponse.status_code, 200)
        self.assertTrue(reponse.data["notification"]["lue"])
        self.assertEqual(reponse.data["non_lues"], 0)
        notification.refresh_from_db()
        self.assertTrue(notification.lue)
        self.assertIsNotNone(notification.lue_le)

    def test_on_ne_lit_pas_la_notification_d_un_autre(self):
        notification = self.creer(self.responsable, "Secrète")
        self.client.force_authenticate(self.juriste)
        reponse = self.client.post(f"{URL}{notification.pk}/lue/", {}, format="json")
        self.assertEqual(reponse.status_code, 404)
        notification.refresh_from_db()
        self.assertFalse(notification.lue)

    def test_tout_marquer_comme_lu_ne_touche_que_les_siennes(self):
        self.creer(self.juriste, "A")
        self.creer(self.juriste, "B")
        autre = self.creer(self.responsable, "C")
        self.client.force_authenticate(self.juriste)
        reponse = self.client.post(URL + "tout-lire/", {}, format="json")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["marquees"], 2)
        self.assertEqual(reponse.data["non_lues"], 0)
        autre.refresh_from_db()
        self.assertFalse(autre.lue)

    def test_lien_vers_le_document(self):
        document = self.deposer_texte("Arrêté A")
        self.creer(self.juriste, "Avec lien", objet=document)
        self.creer(self.juriste, "Sans lien")
        self.client.force_authenticate(self.juriste)
        liens = {n["message"]: n["lien"] for n in self.client.get(URL).data["results"]}
        self.assertEqual(liens["Avec lien"], f"/interne/documents/{document.public_id}")
        self.assertIsNone(liens["Sans lien"])

    def test_pagination(self):
        for numero in range(5):
            self.creer(self.juriste, f"N{numero}")
        self.client.force_authenticate(self.juriste)
        reponse = self.client.get(URL, {"taille": 2})
        self.assertEqual(reponse.data["count"], 5)
        self.assertEqual(len(reponse.data["results"]), 2)
        self.assertIsNotNone(reponse.data["next"])
