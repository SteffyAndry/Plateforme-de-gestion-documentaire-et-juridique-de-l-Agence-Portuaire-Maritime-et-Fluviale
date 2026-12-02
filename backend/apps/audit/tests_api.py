from django.db import connection
from django.test import tag

from apps.accounts import roles
from apps.audit.models import AuditLog
from apps.audit.services import journaliser
from apps.workflow.tests_circuit import BaseCircuit

URL = "/api/audit/"
Action = AuditLog.Action


class ApiAuditTests(BaseCircuit):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.admin_sys = cls.creer_utilisateur("admin_sys", roles.ADMIN_SYSTEME)
        cls.admin_app = cls.creer_utilisateur("admin_app", roles.ADMIN_APPLICATIF)

    def lire(self, utilisateur, chemin="", params=None):
        self.client.force_authenticate(utilisateur)
        return self.client.get(URL + chemin, params or {})

    def test_acces_anonyme_refuse(self):
        for chemin in ("", "options/", "export/", "1/"):
            self.assertIn(self.client.get(URL + chemin).status_code, (401, 403))
        self.assertIn(self.client.post(URL + "verifier/", {}, format="json").status_code, (401, 403))

    def test_roles_autorises_et_refus_journalises(self):
        for utilisateur in (self.admin_sys, self.admin_app):
            with self.subTest(autorise=utilisateur.username):
                self.assertEqual(self.lire(utilisateur).status_code, 200)
        for utilisateur in (self.responsable, self.agent, self.juriste):
            with self.subTest(refuse=utilisateur.username):
                self.assertEqual(self.lire(utilisateur).status_code, 403)
                self.assertTrue(
                    AuditLog.objects.filter(
                        action=Action.REFUS_ACCES,
                        objet_type="audit.auditlog",
                        username_snapshot=utilisateur.username,
                    ).exists()
                )

    def test_options(self):
        complet = self.lire(self.admin_sys, "options/").data
        self.assertEqual(complet["portee"], "complet")
        self.assertTrue(complet["peut_verifier"])
        self.assertIn("ECHEC_CONNEXION", [a["code"] for a in complet["actions"]])
        limite = self.lire(self.responsable, "options/")
        self.assertEqual(limite.status_code, 403)

    def test_filtres(self):
        version = self.deposer("Note de service")
        document = version.document
        journaliser(Action.ECHEC_CONNEXION, username="intrus", resultat=AuditLog.Resultat.ECHEC)

        reponse = self.lire(self.admin_sys, params={"action": "ECHEC_CONNEXION"})
        self.assertEqual([e["utilisateur"] for e in reponse.data["results"]], ["intrus"])
        reponse = self.lire(self.admin_sys, params={"resultat": "ECHEC"})
        self.assertGreaterEqual(reponse.data["count"], 1)
        self.assertTrue(all(e["resultat"] == "ECHEC" for e in reponse.data["results"]))
        self.assertEqual(self.lire(self.admin_sys, params={"utilisateur": "intru"}).data["count"], 1)
        reponse = self.lire(self.admin_sys, params={"objet_id": str(document.public_id)})
        self.assertGreaterEqual(reponse.data["count"], 1)
        self.assertTrue(all(e["objet_id"] == str(document.public_id) for e in reponse.data["results"]))
        self.assertEqual(self.lire(self.admin_sys, params={"date_debut": "2999-01-01"}).data["count"], 0)

    def test_filtres_invalides(self):
        for parametres in (
            {"action": "N_IMPORTE_QUOI"},
            {"date_debut": "2026-05-01", "date_fin": "2026-01-01"},
            {"ip": "pas-une-ip"},
            {"date_debut": "pas-une-date"},
        ):
            with self.subTest(parametres=parametres):
                self.assertEqual(self.lire(self.admin_sys, params=parametres).status_code, 400)

    def test_tri_et_pagination(self):
        for numero in range(5):
            journaliser(Action.CREATION, objet_type="test", objet_id=str(numero))
        reponse = self.lire(self.admin_sys, params={"taille": 2})
        self.assertEqual(len(reponse.data["results"]), 2)
        self.assertIsNotNone(reponse.data["next"])
        premier, second = reponse.data["results"]
        self.assertGreater(premier["rang"], second["rang"])
        self.assertIn("no-store", reponse["Cache-Control"])

    def test_detail_avec_valeurs_et_empreintes(self):
        evenement = journaliser(
            Action.CREATION,
            utilisateur=self.agent,
            objet_type="test",
            objet_id="1",
            ancienne_valeur={"avant": 1},
            nouvelle_valeur={"cle": "valeur"},
        )
        reponse = self.lire(self.admin_sys, f"{evenement.rang}/")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["nouvelle_valeur"], {"cle": "valeur"})
        self.assertEqual(reponse.data["ancienne_valeur"], {"avant": 1})
        self.assertEqual(len(reponse.data["hash_courant"]), 64)
        self.assertEqual(self.lire(self.admin_sys, "999999/").status_code, 404)

    def test_la_consultation_du_journal_est_journalisee(self):
        self.lire(self.admin_sys)
        self.assertTrue(
            AuditLog.objects.filter(
                action=Action.CONSULTATION, objet_type="audit.auditlog", username_snapshot="admin_sys"
            ).exists()
        )

    def test_responsable_juridique_n_a_aucun_acces_au_journal(self):
        for chemin in ("", "options/", "export/", "1/"):
            with self.subTest(chemin=chemin):
                reponse = self.lire(self.responsable, chemin)
                self.assertEqual(reponse.status_code, 403)

        self.client.force_authenticate(self.responsable)
        reponse = self.client.post(URL + "verifier/", {}, format="json")
        self.assertEqual(reponse.status_code, 403)

        self.assertTrue(
            AuditLog.objects.filter(
                action=Action.REFUS_ACCES,
                objet_type="audit.auditlog",
                username_snapshot=self.responsable.username,
            ).exists()
        )

    def test_export_csv(self):
        journaliser(Action.ECHEC_CONNEXION, username="=1+1", resultat=AuditLog.Resultat.ECHEC)
        reponse = self.lire(self.admin_sys, "export/", {"action": "ECHEC_CONNEXION"})
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("text/csv", reponse["Content-Type"])
        self.assertIn("attachment", reponse["Content-Disposition"])
        contenu = b"".join(reponse.streaming_content).decode("utf-8-sig")
        lignes = contenu.strip().splitlines()
        self.assertEqual(len(lignes), 2)  # en-tête + un événement
        self.assertTrue(lignes[0].startswith("rang;horodatage;utilisateur"))
        self.assertIn("'=1+1", lignes[1])  # injection de formule neutralisée
        self.assertTrue(
            AuditLog.objects.filter(action=Action.TELECHARGEMENT, objet_type="audit.auditlog").exists()
        )

    def test_export_refuse_sans_droit(self):
        self.assertEqual(self.lire(self.agent, "export/").status_code, 403)

    def test_verification_d_un_journal_intact(self):
        journaliser(Action.CREATION, objet_type="test", objet_id="1")
        avant = AuditLog.objects.count()
        self.client.force_authenticate(self.admin_sys)
        reponse = self.client.post(URL + "verifier/", {}, format="json")
        self.assertEqual(reponse.status_code, 200)
        self.assertTrue(reponse.data["intact"])
        self.assertEqual(reponse.data["anomalies"], [])
        self.assertEqual(reponse.data["controles"], avant)
        self.assertTrue(
            AuditLog.objects.filter(
                action=Action.CONSULTATION, nouvelle_valeur__verification_chaine=True
            ).exists()
        )

    def test_verification_reservee_aux_administrateurs(self):
        self.client.force_authenticate(self.responsable)
        self.assertEqual(self.client.post(URL + "verifier/", {}, format="json").status_code, 403)
        self.client.force_authenticate(self.admin_app)
        self.assertEqual(self.client.post(URL + "verifier/", {}, format="json").status_code, 200)

    @tag("jdoc_owner_privileged")
    def test_verification_detecte_une_alteration(self):
        cible = journaliser(Action.CREATION, utilisateur=self.agent, objet_type="test", objet_id="1")
        with connection.cursor() as curseur:
            # Termine les contrôles différés avant la modification du schéma.
            curseur.execute("SET CONSTRAINTS ALL IMMEDIATE")

            curseur.execute(
                "ALTER TABLE audit_auditlog DISABLE TRIGGER audit_auditlog_immuable"
            )
            try:
                curseur.execute(
                    "UPDATE audit_auditlog "
                    "SET username_snapshot = 'falsifie' WHERE rang = %s",
                    [cible.rang],
                )
            finally:
                curseur.execute(
                    "ALTER TABLE audit_auditlog ENABLE TRIGGER audit_auditlog_immuable"
                )
        self.client.force_authenticate(self.admin_sys)
        reponse = self.client.post(URL + "verifier/", {}, format="json")
        self.assertEqual(reponse.status_code, 200)
        self.assertFalse(reponse.data["intact"])
        self.assertIn(
            {"rang": cible.rang, "probleme": "contenu modifie"}, reponse.data["anomalies"]
        )
