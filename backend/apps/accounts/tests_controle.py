from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory

from apps.accounts import roles
from apps.accounts.controle import exiger_acces, verifier_acces
from apps.accounts.policy import Action
from apps.audit.models import AuditLog

from . import tests_policy


class ControleAccesTests(tests_policy.FabriqueTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        sa = cls.creer_service("SA", "Service A")
        sb = cls.creer_service("SB", "Service B")
        cls.agent = cls.creer_utilisateur("agent", roles.AGENT_APMF, sa)
        cls.autre = cls.creer_utilisateur("autre", roles.AGENT_APMF, sb)
        cls.admin = cls.creer_utilisateur("admin_sys", roles.ADMIN_SYSTEME)
        cls.proprietaire = cls.creer_utilisateur("proprio", roles.AGENT_APMF, sa)
        cls.interne = cls.creer_document("interne", 2, sa, cls.proprietaire)
        cls.restreint = cls.creer_document("restreint", 4, sa, cls.proprietaire)

    def requete(self, utilisateur, ip="10.0.0.5"):
        requete = RequestFactory().get("/document", REMOTE_ADDR=ip)
        requete.user = utilisateur
        return requete

    def evenements(self, document, action):
        return AuditLog.objects.filter(
            objet_type="ged.document", objet_id=str(document.public_id), action=action
        )

    def test_refus_leve_403_et_journalise(self):
        requete = self.requete(self.autre)
        with self.assertRaises(PermissionDenied):
            exiger_acces(self.autre, Action.CONSULTER, self.restreint, request=requete)
        evenement = self.evenements(self.restreint, AuditLog.Action.REFUS_ACCES).get()
        self.assertEqual(evenement.utilisateur, self.autre)
        self.assertEqual(evenement.username_snapshot, "autre")
        self.assertEqual(evenement.resultat, AuditLog.Resultat.REFUS)
        self.assertEqual(evenement.ip, "10.0.0.5")
        self.assertEqual(evenement.nouvelle_valeur, {"action_demandee": "CONSULTER"})

    def test_consultation_autorisee_journalisee(self):
        requete = self.requete(self.agent)
        self.assertTrue(exiger_acces(self.agent, Action.CONSULTER, self.interne, request=requete))
        evenement = self.evenements(self.interne, AuditLog.Action.CONSULTATION).get()
        self.assertEqual(evenement.utilisateur, self.agent)
        self.assertEqual(evenement.resultat, AuditLog.Resultat.SUCCES)
        self.assertFalse(self.evenements(self.interne, AuditLog.Action.REFUS_ACCES).exists())

    def test_telechargement_autorise_journalise(self):
        exiger_acces(self.agent, Action.TELECHARGER, self.interne, request=self.requete(self.agent))
        self.assertEqual(
            self.evenements(self.interne, AuditLog.Action.TELECHARGEMENT).count(), 1
        )

    def test_modification_autorisee_non_journalisee_ici(self):
        exiger_acces(
            self.proprietaire, Action.MODIFIER, self.interne, request=self.requete(self.proprietaire)
        )
        self.assertFalse(AuditLog.objects.filter(objet_id=str(self.interne.public_id)).exists())

    def test_anonyme_refuse_sans_utilisateur(self):
        anonyme = AnonymousUser()
        with self.assertRaises(PermissionDenied):
            exiger_acces(anonyme, Action.CONSULTER, self.interne, request=self.requete(anonyme))
        evenement = self.evenements(self.interne, AuditLog.Action.REFUS_ACCES).get()
        self.assertIsNone(evenement.utilisateur)
        self.assertEqual(evenement.resultat, AuditLog.Resultat.REFUS)

    def test_administrateur_systeme_refuse(self):
        self.assertFalse(
            verifier_acces(
                self.admin, Action.CONSULTER, self.interne, request=self.requete(self.admin)
            )
        )
        evenement = self.evenements(self.interne, AuditLog.Action.REFUS_ACCES).get()
        self.assertEqual(evenement.username_snapshot, "admin_sys")

    def test_verifier_acces_ne_leve_pas(self):
        self.assertFalse(verifier_acces(self.autre, Action.TELECHARGER, self.restreint))
        self.assertEqual(self.evenements(self.restreint, AuditLog.Action.REFUS_ACCES).count(), 1)

    def test_action_inconnue(self):
        with self.assertRaises(ValueError):
            verifier_acces(self.agent, "ACTION_INVENTEE", self.interne)
