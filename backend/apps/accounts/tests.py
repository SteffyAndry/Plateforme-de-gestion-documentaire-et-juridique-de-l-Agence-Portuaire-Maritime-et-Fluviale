from datetime import timedelta
from io import StringIO

from django.contrib.auth.models import AnonymousUser, Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from . import roles
from .models import Utilisateur


class ExpirationCompteTests(SimpleTestCase):
    def test_compte_sans_expiration(self):
        u = Utilisateur(username="a", email="a@apmf.local")
        self.assertFalse(u.est_expire())

    def test_compte_expire(self):
        u = Utilisateur(
            username="b",
            email="b@apmf.local",
            date_expiration=timezone.now() - timedelta(days=1),
        )
        self.assertTrue(u.est_expire())

    def test_compte_pas_encore_expire(self):
        u = Utilisateur(
            username="c",
            email="c@apmf.local",
            date_expiration=timezone.now() + timedelta(days=1),
        )
        self.assertFalse(u.est_expire())


class RolesTests(TestCase):
    def setUp(self):
        self.user = Utilisateur.objects.create_user("agent", "agent@apmf.local", "motdepasse-long-1")

    def test_les_cinq_roles_existent_apres_migration(self):
        noms = set(Group.objects.filter(name__startswith="ROLE_").values_list("name", flat=True))
        self.assertEqual(noms, set(roles.ROLES))

    def test_sans_role_par_defaut(self):
        self.assertEqual(roles.roles_de(self.user), set())

    def test_attribuer_et_verifier_un_role(self):
        roles.attribuer_role(self.user, roles.AGENT_JURIDIQUE)
        self.assertTrue(roles.utilisateur_a_role(self.user, roles.AGENT_JURIDIQUE))
        self.assertFalse(roles.utilisateur_a_role(self.user, roles.RESPONSABLE_JURIDIQUE))

    def test_cumul_de_roles(self):
        roles.attribuer_role(self.user, roles.AGENT_APMF)
        roles.attribuer_role(self.user, roles.AGENT_JURIDIQUE)
        self.assertEqual(roles.roles_de(self.user), {roles.AGENT_APMF, roles.AGENT_JURIDIQUE})

    def test_retirer_un_role(self):
        roles.attribuer_role(self.user, roles.AGENT_APMF)
        roles.retirer_role(self.user, roles.AGENT_APMF)
        self.assertEqual(roles.roles_de(self.user), set())

    def test_role_inconnu_refuse(self):
        with self.assertRaises(ValueError):
            roles.attribuer_role(self.user, "ROLE_INVENTE")

    def test_un_groupe_quelconque_n_est_pas_un_role(self):
        groupe = Group.objects.create(name="Equipe-projet")
        self.user.groups.add(groupe)
        self.assertEqual(roles.roles_de(self.user), set())

    def test_anonyme_sans_role(self):
        self.assertEqual(roles.roles_de(AnonymousUser()), set())
        self.assertEqual(roles.roles_de(None), set())

    def test_compte_desactive_sans_role(self):
        roles.attribuer_role(self.user, roles.AGENT_JURIDIQUE)
        Utilisateur.objects.filter(pk=self.user.pk).update(is_active=False)
        self.user.refresh_from_db()
        self.assertEqual(roles.roles_de(self.user), set())

    def test_compte_expire_sans_role(self):
        roles.attribuer_role(self.user, roles.AGENT_JURIDIQUE)
        Utilisateur.objects.filter(pk=self.user.pk).update(
            date_expiration=timezone.now() - timedelta(days=1)
        )
        self.user.refresh_from_db()
        self.assertEqual(roles.roles_de(self.user), set())


class CommandeDemoTests(TestCase):
    @override_settings(DEBUG=True)
    def test_cree_un_compte_par_role(self):
        sortie = StringIO()
        call_command("creer_utilisateurs_demo", mot_de_passe="MotDePasseDemo-2026", stdout=sortie)
        self.assertEqual(Utilisateur.objects.filter(username__in=[
            "admin_sys", "admin_app", "agent_jur", "resp_jur", "agent_apmf"]).count(), 5)
        resp = Utilisateur.objects.get(username="resp_jur")
        self.assertEqual(roles.roles_de(resp), {roles.RESPONSABLE_JURIDIQUE})
        self.assertTrue(resp.check_password("MotDePasseDemo-2026"))

    @override_settings(DEBUG=True)
    def test_relancer_la_commande_ne_duplique_rien(self):
        for _ in range(2):
            call_command("creer_utilisateurs_demo", mot_de_passe="MotDePasseDemo-2026", stdout=StringIO())
        self.assertEqual(Utilisateur.objects.filter(username="agent_jur").count(), 1)

    @override_settings(DEBUG=False)
    def test_refusee_hors_developpement(self):
        with self.assertRaises(CommandError):
            call_command("creer_utilisateurs_demo", mot_de_passe="x", stdout=StringIO())
