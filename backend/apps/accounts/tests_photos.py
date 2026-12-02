import tempfile
from io import BytesIO
from pathlib import Path

from django.test import override_settings
from PIL import Image
from rest_framework.test import APIClient
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.accounts import roles, tests_policy
from apps.audit.models import AuditLog


MA_PHOTO = "/api/auth/photo/"


class PhotosProfilTests(tests_policy.FabriqueTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        service = cls.creer_service("PHOTO", "Service photos")

        cls.agent_a = cls.creer_utilisateur(
            "photo_agent_a", roles.AGENT_APMF, service
        )
        cls.agent_b = cls.creer_utilisateur(
            "photo_agent_b", roles.AGENT_APMF, service
        )
        cls.admin = cls.creer_utilisateur(
            "photo_admin", roles.ADMIN_APPLICATIF, service
        )
        cls.admin_sys = cls.creer_utilisateur(
            "photo_admin_sys", roles.ADMIN_SYSTEME
        )

    def setUp(self):
        super().setUp()

        self.stockage = tempfile.TemporaryDirectory()
        self.addCleanup(self.stockage.cleanup)

        self.reglages_stockage = override_settings(
            STOCKAGE_ROOT=Path(self.stockage.name)
        )
        self.reglages_stockage.enable()
        self.addCleanup(self.reglages_stockage.disable)

        self.client = APIClient()
        self.client.force_authenticate(self.agent_a)

    def image(self, format_image="JPEG", nom=None):
        tampon = BytesIO()
        Image.new("RGB", (32, 32), color=(50, 110, 180)).save(
            tampon,
            format=format_image,
        )

        contenu = tampon.getvalue()

        if nom is None:
            nom = "photo.jpg" if format_image == "JPEG" else f"photo.{format_image.lower()}"

        types = {
            "JPEG": "image/jpeg",
            "PNG": "image/png",
            "GIF": "image/gif",
        }

        return SimpleUploadedFile(
            nom,
            contenu,
            content_type=types.get(format_image, "application/octet-stream"),
        )

    def chemin_fichier(self, utilisateur):
        return Path(self.stockage.name) / utilisateur.photo_profil

    def televerser_photo_agent(self, utilisateur=None, format_image="JPEG"):
        utilisateur = utilisateur or self.agent_a

        client = APIClient()
        client.force_authenticate(utilisateur)

        return client.post(
            MA_PHOTO,
            {"photo": self.image(format_image)},
            format="multipart",
        )

    def test_ajout_photo_jpeg_et_lecture_par_proprietaire(self):
        reponse = self.client.post(
            MA_PHOTO,
            {"photo": self.image("JPEG")},
            format="multipart",
        )

        self.assertEqual(reponse.status_code, 200)

        self.agent_a.refresh_from_db()

        self.assertTrue(self.agent_a.photo_profil.startswith("profils/"))
        self.assertTrue(self.chemin_fichier(self.agent_a).is_file())
        self.assertEqual(
            reponse.data["photo_url"],
            f"/api/auth/photo/{self.agent_a.pk}/",
        )

        lecture = self.client.get(reponse.data["photo_url"])

        self.assertEqual(lecture.status_code, 200)
        self.assertEqual(lecture["Content-Type"], "image/jpeg")
        self.assertEqual(lecture["Cache-Control"], "private, no-store")
        self.assertEqual(lecture["X-Content-Type-Options"], "nosniff")

        contenu = lecture.content
        self.assertTrue(contenu.startswith(b"\xff\xd8"))

        self.assertTrue(
            AuditLog.objects.filter(
                objet_type="accounts.utilisateur",
                objet_id=str(self.agent_a.pk),
                nouvelle_valeur__photo_profil=True,
            ).exists()
        )

    def test_ajout_photo_png(self):
        reponse = self.client.post(
            MA_PHOTO,
            {"photo": self.image("PNG")},
            format="multipart",
        )

        self.assertEqual(reponse.status_code, 200)

        self.agent_a.refresh_from_db()

        self.assertTrue(self.agent_a.photo_profil.endswith(".png"))
        self.assertTrue(self.chemin_fichier(self.agent_a).is_file())

        lecture = self.client.get(
            f"/api/auth/photo/{self.agent_a.pk}/"
        )

        self.assertEqual(lecture.status_code, 200)
        self.assertEqual(lecture["Content-Type"], "image/png")

    def test_un_agent_ne_peut_pas_lire_la_photo_d_un_autre_agent(self):
        ajout = self.televerser_photo_agent(self.agent_a)
        self.assertEqual(ajout.status_code, 200)

        autre_client = APIClient()
        autre_client.force_authenticate(self.agent_b)

        lecture = autre_client.get(
            f"/api/auth/photo/{self.agent_a.pk}/"
        )

        self.assertEqual(lecture.status_code, 404)

    def test_administrateur_applicatif_peut_lire_une_photo(self):
        ajout = self.televerser_photo_agent(self.agent_a)
        self.assertEqual(ajout.status_code, 200)

        client_admin = APIClient()
        client_admin.force_authenticate(self.admin)

        lecture = client_admin.get(
            f"/api/auth/photo/{self.agent_a.pk}/"
        )

        self.assertEqual(lecture.status_code, 200)

    def test_administrateur_peut_ajouter_photo_a_un_compte_gerable(self):
        client_admin = APIClient()
        client_admin.force_authenticate(self.admin)

        url = f"/api/admin/utilisateurs/{self.agent_b.pk}/photo/"

        reponse = client_admin.post(
            url,
            {"photo": self.image("PNG")},
            format="multipart",
        )

        self.assertEqual(reponse.status_code, 200)

        self.agent_b.refresh_from_db()

        self.assertTrue(self.agent_b.photo_profil)
        self.assertTrue(self.chemin_fichier(self.agent_b).is_file())
        self.assertEqual(
            reponse.data["photo_url"],
            f"/api/auth/photo/{self.agent_b.pk}/",
        )

    def test_administrateur_ne_peut_pas_gerer_un_compte_admin_systeme(self):
        client_admin = APIClient()
        client_admin.force_authenticate(self.admin)

        url = f"/api/admin/utilisateurs/{self.admin_sys.pk}/photo/"

        reponse = client_admin.post(
            url,
            {"photo": self.image("JPEG")},
            format="multipart",
        )

        self.assertEqual(reponse.status_code, 404)

        self.admin_sys.refresh_from_db()
        self.assertEqual(self.admin_sys.photo_profil, "")

    def test_agent_ne_peut_pas_utiliser_route_administration(self):
        url = f"/api/admin/utilisateurs/{self.agent_b.pk}/photo/"

        reponse = self.client.post(
            url,
            {"photo": self.image("JPEG")},
            format="multipart",
        )

        self.assertEqual(reponse.status_code, 403)

        self.agent_b.refresh_from_db()
        self.assertEqual(self.agent_b.photo_profil, "")

    def test_format_gif_refuse(self):
        reponse = self.client.post(
            MA_PHOTO,
            {"photo": self.image("GIF", "photo.gif")},
            format="multipart",
        )

        self.assertEqual(reponse.status_code, 400)
        self.assertIn("photo", reponse.data)

        self.agent_a.refresh_from_db()
        self.assertEqual(self.agent_a.photo_profil, "")

    def test_fichier_superieur_a_cinq_mo_refuse(self):
        contenu = b"x" * (5 * 1024 * 1024 + 1)

        fichier = SimpleUploadedFile(
            "photo.png",
            contenu,
            content_type="image/png",
        )

        reponse = self.client.post(
            MA_PHOTO,
            {"photo": fichier},
            format="multipart",
        )

        self.assertEqual(reponse.status_code, 400)
        self.assertIn("photo", reponse.data)

        self.agent_a.refresh_from_db()
        self.assertEqual(self.agent_a.photo_profil, "")

    def test_fichier_image_endommage_refuse(self):
        fichier = SimpleUploadedFile(
            "photo.jpg",
            b"ceci n'est pas une image JPEG",
            content_type="image/jpeg",
        )

        reponse = self.client.post(
            MA_PHOTO,
            {"photo": fichier},
            format="multipart",
        )

        self.assertEqual(reponse.status_code, 400)

        self.agent_a.refresh_from_db()
        self.assertEqual(self.agent_a.photo_profil, "")

    def test_remplacement_supprime_ancienne_photo_apres_commit(self):
        premier = self.client.post(
            MA_PHOTO,
            {"photo": self.image("JPEG", "premiere.jpg")},
            format="multipart",
        )

        self.assertEqual(premier.status_code, 200)

        self.agent_a.refresh_from_db()
        ancien_fichier = self.chemin_fichier(self.agent_a)

        self.assertTrue(ancien_fichier.is_file())

        with self.captureOnCommitCallbacks(execute=True):
            second = self.client.post(
                MA_PHOTO,
                {"photo": self.image("PNG", "seconde.png")},
                format="multipart",
            )

        self.assertEqual(second.status_code, 200)

        self.agent_a.refresh_from_db()
        nouveau_fichier = self.chemin_fichier(self.agent_a)

        self.assertTrue(nouveau_fichier.is_file())
        self.assertNotEqual(ancien_fichier, nouveau_fichier)
        self.assertFalse(ancien_fichier.exists())

    def test_suppression_photo(self):
        ajout = self.client.post(
            MA_PHOTO,
            {"photo": self.image("JPEG")},
            format="multipart",
        )

        self.assertEqual(ajout.status_code, 200)

        self.agent_a.refresh_from_db()
        fichier = self.chemin_fichier(self.agent_a)

        self.assertTrue(fichier.is_file())

        with self.captureOnCommitCallbacks(execute=True):
            suppression = self.client.delete(MA_PHOTO)

        self.assertEqual(suppression.status_code, 200)
        self.assertIsNone(suppression.data["photo_url"])

        self.agent_a.refresh_from_db()

        self.assertEqual(self.agent_a.photo_profil, "")
        self.assertFalse(fichier.exists())

        self.assertTrue(
            AuditLog.objects.filter(
                objet_type="accounts.utilisateur",
                objet_id=str(self.agent_a.pk),
                nouvelle_valeur__photo_profil=False,
            ).exists()
        )

    def test_acces_anonyme_refuse(self):
        client_anonyme = APIClient()

        reponse_ajout = client_anonyme.post(
            MA_PHOTO,
            {"photo": self.image("JPEG")},
            format="multipart",
        )

        reponse_lecture = client_anonyme.get(
            f"/api/auth/photo/{self.agent_a.pk}/"
        )

        self.assertIn(reponse_ajout.status_code, (401, 403))
        self.assertIn(reponse_lecture.status_code, (401, 403))
