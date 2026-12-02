from django.db import IntegrityError, connection, transaction
from django.test import RequestFactory, TestCase, tag

from apps.accounts.models import Service, Utilisateur
from apps.referentiels.models import NiveauConfidentialite, TypeDocument
from apps.ged.models import Document

from .models import AuditLog
from .services import adresse_ip, journaliser


class BaseAudit(TestCase):
    def setUp(self):
        self.user = Utilisateur.objects.create_user("agent", "agent@apmf.local", "motdepasse-long-1")

    def anomalies(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT rang_ligne, probleme FROM audit_verifier_chaine()")
            return cursor.fetchall()

    def executer_en_dehors_du_trigger(self, *requetes):
        """Désactive le trigger d'immuabilité puis exécute des requêtes (simule une altération par un superutilisateur)."""
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            cursor.execute("ALTER TABLE audit_auditlog DISABLE TRIGGER audit_auditlog_immuable")
            for requete, params in requetes:
                cursor.execute(requete, params)

    def evenement(self, **extra):
        valeurs = dict(action=AuditLog.Action.CREATION, utilisateur=self.user, username="agent")
        valeurs.update(extra)
        return journaliser(**valeurs)


class JournalisationTests(BaseAudit):
    def test_evenement_enregistre(self):
        ligne = self.evenement(objet_type="ged.document", objet_id="42")
        ligne.refresh_from_db()
        self.assertEqual(ligne.action, "CREATION")
        self.assertEqual(ligne.username_snapshot, "agent")
        self.assertEqual(ligne.objet_id, "42")

    def test_valeurs_avant_apres(self):
        ligne = self.evenement(
            action=AuditLog.Action.CHANGEMENT_STATUT,
            ancienne_valeur={"statut": "non_verifie"},
            nouvelle_valeur={"statut": "en_vigueur"},
        )
        ligne.refresh_from_db()
        self.assertEqual(ligne.ancienne_valeur["statut"], "non_verifie")
        self.assertEqual(ligne.nouvelle_valeur["statut"], "en_vigueur")

    def test_objet_identifie_par_son_public_id(self):
        service = Service.objects.create(code="SJ", libelle="SJ", niveau="SERVICE")
        document = Document.objects.create(
            titre="Note",
            type_document=TypeDocument.objects.get(code="note"),
            service=service,
            proprietaire=self.user,
            niveau_confidentialite=NiveauConfidentialite.objects.get(code="interne"),
        )
        ligne = journaliser(AuditLog.Action.CONSULTATION, utilisateur=self.user, objet=document)
        self.assertEqual(ligne.objet_type, "ged.document")
        self.assertEqual(ligne.objet_id, str(document.public_id))

    def test_adresse_ip_et_agent_depuis_la_requete(self):
        requete = RequestFactory().get("/", HTTP_USER_AGENT="Firefox", REMOTE_ADDR="10.1.2.3")
        requete.user = self.user
        ligne = journaliser(AuditLog.Action.CONSULTATION, request=requete)
        ligne.refresh_from_db()
        self.assertEqual(ligne.ip, "10.1.2.3")
        self.assertEqual(ligne.user_agent, "Firefox")
        self.assertEqual(ligne.utilisateur, self.user)

    def test_adresse_ip_via_proxy(self):
        requete = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="203.0.113.7, 10.0.0.1")
        self.assertEqual(adresse_ip(requete), "203.0.113.7")

    def test_adresse_ip_invalide_ignoree(self):
        requete = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="pas-une-ip")
        self.assertIsNone(adresse_ip(requete))


class ConnexionTests(BaseAudit):
    def test_connexion_reussie_journalisee(self):
        self.assertTrue(self.client.login(username="agent", password="motdepasse-long-1"))
        ligne = AuditLog.objects.get(action="CONNEXION")
        self.assertEqual(ligne.utilisateur, self.user)

    def test_echec_de_connexion_journalise(self):
        self.assertFalse(self.client.login(username="agent", password="mauvais"))
        ligne = AuditLog.objects.get(action="ECHEC_CONNEXION")
        self.assertEqual(ligne.username_snapshot, "agent")
        self.assertEqual(ligne.resultat, "ECHEC")

    def test_mot_de_passe_jamais_journalise(self):
        self.client.login(username="agent", password="secret-tres-prive")
        for ligne in AuditLog.objects.all():
            self.assertNotIn("secret-tres-prive", str(ligne.__dict__))

    def test_deconnexion_journalisee(self):
        self.client.login(username="agent", password="motdepasse-long-1")
        self.client.logout()
        self.assertTrue(AuditLog.objects.filter(action="DECONNEXION").exists())


class ImmuabiliteTests(BaseAudit):
    @tag("jdoc_owner_privileged")
    def test_modification_refusee_par_la_base(self):
        ligne = self.evenement()
        with self.assertRaises(IntegrityError), transaction.atomic():
            AuditLog.objects.filter(pk=ligne.pk).update(action="REJET")

    @tag("jdoc_owner_privileged")
    def test_suppression_refusee_par_la_base(self):
        ligne = self.evenement()
        with self.assertRaises(IntegrityError), transaction.atomic():
            AuditLog.objects.filter(pk=ligne.pk).delete()

    @tag("jdoc_owner_privileged")
    def test_truncate_refuse_par_la_base(self):
        self.evenement()
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
                cursor.execute("TRUNCATE audit_auditlog")

    def test_modele_refuse_la_modification(self):
        ligne = self.evenement()
        ligne.action = "REJET"
        with self.assertRaises(PermissionError):
            ligne.save()

    def test_modele_refuse_la_suppression(self):
        ligne = self.evenement()
        with self.assertRaises(PermissionError):
            ligne.delete()

    def test_compte_applicatif_sans_droit_de_modification(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = 'jdoc_app'")
            if cursor.fetchone() is None:
                self.skipTest("Le rôle jdoc_app n'existe pas sur ce serveur.")
            cursor.execute(
                "SELECT has_table_privilege('jdoc_app', 'audit_auditlog', 'UPDATE'),"
                " has_table_privilege('jdoc_app', 'audit_auditlog', 'DELETE'),"
                " has_table_privilege('jdoc_app', 'audit_auditlog', 'TRUNCATE')"
            )
            self.assertEqual(cursor.fetchone(), (False, False, False))


class ChainageTests(BaseAudit):
    def test_rangs_consecutifs_et_chainage(self):
        a, b, c = self.evenement(), self.evenement(), self.evenement()
        for ligne in (a, b, c):
            ligne.refresh_from_db()
        self.assertEqual([a.rang, b.rang, c.rang], [a.rang, a.rang + 1, a.rang + 2])
        self.assertEqual(b.hash_precedent, a.hash_courant)
        self.assertEqual(c.hash_precedent, b.hash_courant)
        self.assertEqual(len(a.hash_courant), 64)

    def test_valeurs_de_chainage_fournies_par_le_client_ignorees(self):
        ligne = AuditLog.objects.create(
            action="CREATION", rang=999, hash_precedent="x" * 64, hash_courant="y" * 64
        )
        ligne.refresh_from_db()
        self.assertNotEqual(ligne.rang, 999)
        self.assertNotEqual(ligne.hash_courant, "y" * 64)

    def test_journal_intact_sans_anomalie(self):
        self.evenement()
        self.evenement(ancienne_valeur={"a": 1}, nouvelle_valeur={"a": 2})
        self.assertEqual(self.anomalies(), [])

    @tag("jdoc_owner_privileged")
    def test_modification_detectee_par_le_controle(self):
        a = self.evenement()
        self.evenement()
        self.executer_en_dehors_du_trigger(
            ("UPDATE audit_auditlog SET action = 'REJET' WHERE id = %s", [a.pk])
        )
        problemes = [p for _r, p in self.anomalies()]
        self.assertIn("contenu modifie", problemes)

    @tag("jdoc_owner_privileged")
    def test_suppression_detectee_par_le_controle(self):
        a = self.evenement()
        self.evenement()
        self.evenement()
        self.executer_en_dehors_du_trigger(
            ("DELETE FROM audit_auditlog WHERE id = %s", [a.pk + 1])
        )
        problemes = [p for _r, p in self.anomalies()]
        self.assertIn("ligne manquante avant ce rang", problemes)
        self.assertIn("chainage rompu", problemes)
