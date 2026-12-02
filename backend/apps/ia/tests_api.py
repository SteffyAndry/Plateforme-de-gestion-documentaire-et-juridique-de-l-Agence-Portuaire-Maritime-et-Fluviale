from unittest.mock import patch

from django.contrib.auth.models import Group
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts import roles
from apps.accounts.models import Utilisateur


URL = "/api/ia/"
UUID_INCONNU = "00000000-0000-0000-0000-000000000001"

ROLES_AUTORISES = (
    roles.AGENT_APMF,
    roles.AGENT_JURIDIQUE,
    roles.RESPONSABLE_JURIDIQUE,
)


class AssistantIADroitsTests(TestCase):
    @classmethod
    def creer_utilisateur(cls, username, role=None):
        utilisateur = Utilisateur.objects.create_user(
            username,
            f"{username}@apmf.local",
            "MotTest-JDoc-2026!",
        )
        if role:
            groupe, _ = Group.objects.get_or_create(name=role)
            utilisateur.groups.add(groupe)
        return utilisateur

    @classmethod
    def setUpTestData(cls):
        cls.autorises = {
            role: cls.creer_utilisateur(f"ia_{index}", role)
            for index, role in enumerate(ROLES_AUTORISES)
        }
        cls.admin_sys = cls.creer_utilisateur("ia_admin_sys", roles.ADMIN_SYSTEME)
        cls.admin_app = cls.creer_utilisateur("ia_admin_app", roles.ADMIN_APPLICATIF)
        cls.sans_role = cls.creer_utilisateur("ia_sans_role")

    def setUp(self):
        self.client = APIClient()

    def test_les_trois_roles_autorises_peuvent_utiliser_toutes_les_fonctions(self):
        for role, utilisateur in self.autorises.items():
            with self.subTest(role=role):
                self.client.force_authenticate(utilisateur)

                liste = self.client.get(URL + "conversations/")
                self.assertEqual(liste.status_code, 200, liste.data)

                creation = self.client.post(
                    URL + "conversations/",
                    {"titre": "Test de permission"},
                    format="json",
                )
                self.assertEqual(creation.status_code, 201, creation.data)

                public_id = creation.data["public_id"]
                detail_url = URL + f"conversations/{public_id}/"

                with patch(
                    "apps.ia.api.agent.repondre",
                    return_value=("Réponse de test", []),
                ):
                    message = self.client.post(
                        detail_url,
                        {"message": "Bonjour"},
                        format="json",
                    )

                self.assertEqual(message.status_code, 200, message.data)

                detail = self.client.get(detail_url)
                self.assertEqual(detail.status_code, 200, detail.data)

                with patch(
                    "apps.ia.api.agent_export.construire",
                    return_value=(b"export de test", "test.pdf", "application/pdf"),
                ):
                    export = self.client.get(URL + "export/?fmt=pdf")

                self.assertEqual(export.status_code, 200)

                suppression = self.client.delete(
                    URL + f"conversations/{public_id}/supprimer/"
                )
                self.assertEqual(suppression.status_code, 204)

    def test_administrateurs_sans_role_autorise_et_utilisateur_sans_role_sont_refuses(self):
        utilisateurs = (self.admin_sys, self.admin_app, self.sans_role)

        for utilisateur in utilisateurs:
            with self.subTest(utilisateur=utilisateur.username):
                self.client.force_authenticate(utilisateur)
                detail_url = URL + f"conversations/{UUID_INCONNU}/"

                reponses = (
                    self.client.get(URL + "conversations/"),
                    self.client.post(
                        URL + "conversations/",
                        {"titre": "Interdit"},
                        format="json",
                    ),
                    self.client.get(detail_url),
                    self.client.post(
                        detail_url,
                        {"message": "Interdit"},
                        format="json",
                    ),
                    self.client.delete(
                        URL + f"conversations/{UUID_INCONNU}/supprimer/"
                    ),
                    self.client.get(URL + "export/?fmt=pdf"),
                )

                for reponse in reponses:
                    self.assertEqual(reponse.status_code, 403, reponse.data)
