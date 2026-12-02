import hashlib

from django.core.cache import cache
from django.core.signals import request_finished
from django.db import close_old_connections
from rest_framework.test import APIClient

from apps.accounts import roles, tests_policy
from apps.audit.models import AuditLog
from apps.ged import fichiers, services
from apps.ged.models import Document
from apps.ged.tests_depot import PDF, StockageTemporaire, televerse
from apps.indexation.models import TraitementFichier

RACINE = "/api/documents/"


def lire(reponse):
    """Consomme une réponse en flux et libère le fichier (utile sous Windows).

    À la fin d'une réponse en flux, le client de test déclenche close_old_connections, qui
    fermerait la connexion de la transaction de test et ferait échouer les tests suivants.
    On le débranche pendant la lecture.
    """
    request_finished.disconnect(close_old_connections)
    try:
        return b"".join(reponse.streaming_content)
    finally:
        request_finished.connect(close_old_connections)


class ApiFichiersTests(StockageTemporaire, tests_policy.FabriqueTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.service_a = cls.creer_service("SA", "Service A")
        cls.service_b = cls.creer_service("SB", "Service B")
        cls.agent = cls.creer_utilisateur("agent", roles.AGENT_APMF, cls.service_a)
        cls.autre = cls.creer_utilisateur("autre", roles.AGENT_APMF, cls.service_b)
        cls.admin = cls.creer_utilisateur("admin_sys", roles.ADMIN_SYSTEME)

    def setUp(self):
        super().setUp()
        cache.clear()
        self.client = APIClient()
        self.client.force_authenticate(self.agent)

    def donnees(self, nom="note.pdf", contenu=PDF, **extra):
        base = {
            "fichier": televerse(nom, contenu),
            "titre": "Note de service",
            "type_document": self.type_doc.code,
            "niveau_confidentialite": self.niveaux[2].code,
        }
        base.update(extra)
        return base

    def deposer(self, rang=2):
        return services.deposer_document(
            auteur=self.agent,
            fichier=televerse("note.pdf", PDF),
            champs={
                "titre": "Note",
                "type_document": self.type_doc,
                "service": self.service_a,
                "niveau_confidentialite": self.niveaux[rang],
            },
        )

    def evenements(self, action, **filtres):
        return AuditLog.objects.filter(action=action, **filtres)

    # -- dépôt ---------------------------------------------------------------

    def test_depot_par_api(self):
        reponse = self.client.post(RACINE, self.donnees(), format="multipart")
        self.assertEqual(reponse.status_code, 201)
        self.assertEqual(reponse.data["document"]["titre"], "Note de service")
        self.assertEqual(reponse.data["version"]["numero"], 1)
        self.assertEqual(reponse.data["version"]["sha256"], hashlib.sha256(PDF).hexdigest())
        document = Document.objects.get(public_id=reponse.data["document"]["public_id"])
        self.assertEqual(document.service, self.service_a)
        self.assertEqual(document.proprietaire, self.agent)
        tache = TraitementFichier.objects.get(version=document.version_courante)
        self.assertEqual(tache.type, TraitementFichier.Type.INDEXATION)
        self.assertEqual(tache.statut, TraitementFichier.Statut.EN_ATTENTE)

    def test_depot_fichier_refuse(self):
        reponse = self.client.post(
            RACINE, self.donnees("virus.exe", b"MZ\x90\x00"), format="multipart"
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("Extension", reponse.data["detail"])
        self.assertEqual(Document.objects.count(), 0)

    def test_depot_anonyme_refuse(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post(RACINE, self.donnees(), format="multipart").status_code, 403)

    def test_depot_refuse_a_l_administrateur(self):
        self.client.force_authenticate(self.admin)
        reponse = self.client.post(RACINE, self.donnees(), format="multipart")
        self.assertEqual(reponse.status_code, 403)
        refus = self.evenements(AuditLog.Action.REFUS_ACCES, username_snapshot="admin_sys").get()
        self.assertEqual(refus.nouvelle_valeur["action_demandee"], "DEPOSER")

    def test_depot_juridique_refuse_a_l_agent(self):
        reponse = self.client.post(
            RACINE, self.donnees(est_juridique="true"), format="multipart"
        )
        self.assertEqual(reponse.status_code, 403)
        self.assertEqual(Document.objects.count(), 0)

    def test_service_non_autorise(self):
        reponse = self.client.post(
            RACINE, self.donnees(service=self.service_b.code), format="multipart"
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("service", reponse.data)

    def test_referentiel_inconnu(self):
        reponse = self.client.post(
            RACINE, self.donnees(type_document="inexistant"), format="multipart"
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("type_document", reponse.data)

    # -- versions --------------------------------------------------------------

    def test_ajout_et_liste_des_versions(self):
        version = self.deposer()
        url = f"{RACINE}{version.document.public_id}/versions/"
        reponse = self.client.post(
            url,
            {"fichier": televerse("v2.pdf", PDF + b"%v2\n"), "motif": "Correction"},
            format="multipart",
        )
        self.assertEqual(reponse.status_code, 201)
        self.assertEqual(reponse.data["numero"], 2)
        liste = self.client.get(url)
        self.assertEqual(liste.status_code, 200)
        self.assertEqual([v["numero"] for v in liste.data], [1, 2])

    def test_ajout_de_version_refuse(self):
        version = self.deposer()
        self.client.force_authenticate(self.autre)
        reponse = self.client.post(
            f"{RACINE}{version.document.public_id}/versions/",
            {"fichier": televerse("v2.pdf", PDF + b"%v2\n")},
            format="multipart",
        )
        self.assertEqual(reponse.status_code, 403)
        self.assertEqual(version.document.versions.count(), 1)


    # -- sécurité API / consultation -------------------------------------------

    def test_document_detail_refuse_anonyme(self):
        version = self.deposer()

        self.client.force_authenticate(None)

        reponse = self.client.get(
            f"{RACINE}{version.document.public_id}/"
        )

        self.assertEqual(reponse.status_code, 403)

    def test_document_detail_refuse_sans_droit(self):
        version = self.deposer(rang=4)

        self.client.force_authenticate(self.autre)

        reponse = self.client.get(
            f"{RACINE}{version.document.public_id}/"
        )

        self.assertEqual(reponse.status_code, 403)

        refus = self.evenements(
            AuditLog.Action.REFUS_ACCES,
            objet_id=str(version.document.public_id),
        ).filter(
            nouvelle_valeur={"action_demandee": "CONSULTER"}
        )

        self.assertTrue(refus.exists())

    def test_liste_documents_respecte_les_droits(self):
        document_non_autorise = self.deposer(rang=4)

        self.client.force_authenticate(self.autre)

        reponse = self.client.get(RACINE)

        self.assertEqual(reponse.status_code, 200)

        resultats = reponse.data["results"]

        ids = {
            item["public_id"]
            for item in resultats
        }

        self.assertNotIn(
            str(document_non_autorise.document.public_id),
            ids,
        )

    def test_document_confidentiel_refuse_service_different_et_journalise(self):
        version = self.deposer(rang=3)
        self.client.force_authenticate(self.autre)

        reponse = self.client.get(
            f"{RACINE}{version.document.public_id}/"
        )

        self.assertEqual(reponse.status_code, 403)

        refus = self.evenements(
            AuditLog.Action.REFUS_ACCES,
            objet_id=str(version.document.public_id),
            utilisateur=self.autre,
            resultat=AuditLog.Resultat.REFUS,
        ).filter(
            nouvelle_valeur={"action_demandee": "CONSULTER"}
        )

        self.assertTrue(refus.exists())

    def test_liste_exclut_confidentiel_d_un_autre_service(self):
        version = self.deposer(rang=3)
        self.client.force_authenticate(self.autre)

        reponse = self.client.get(RACINE)

        self.assertEqual(reponse.status_code, 200)

        ids = {
            item["public_id"]
            for item in reponse.data["results"]
        }

        self.assertNotIn(
            str(version.document.public_id),
            ids,
        )

    def test_liste_versions_refuse_sans_droit(self):
        version = self.deposer(rang=4)

        self.client.force_authenticate(self.autre)

        reponse = self.client.get(
            f"{RACINE}{version.document.public_id}/versions/"
        )

        self.assertEqual(reponse.status_code, 403)

    def test_telechargement_definit_des_headers_de_securite(self):
        version = self.deposer()

        reponse = self.client.get(
            f"{RACINE}{version.document.public_id}/fichier/"
        )

        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(
            reponse["X-Content-Type-Options"],
            "nosniff",
        )
        self.assertEqual(
            reponse["Cache-Control"],
            "private, no-store",
        )

        lire(reponse)
    def test_consultation_version_courante(self):
        version = self.deposer()

        reponse = self.client.get(
            f"{RACINE}{version.document.public_id}/consulter/"
        )

        self.assertEqual(reponse.status_code, 200)
        self.assertIn("inline", reponse["Content-Disposition"])
        self.assertEqual(reponse["Content-Type"], "application/pdf")
        self.assertEqual(reponse["X-Content-Type-Options"], "nosniff")
        self.assertEqual(reponse["Cache-Control"], "private, no-cache")
        contenu = lire(reponse)
        self.assertTrue(contenu.startswith(b"%PDF-"))
        self.assertEqual(contenu, PDF)
        self.assertEqual(
            self.evenements(
                AuditLog.Action.CONSULTATION,
                objet_id=str(version.document.public_id),
                resultat=AuditLog.Resultat.SUCCES,
            ).count(),
            1,
        )

    def test_consultation_version_precise(self):
        version = self.deposer()

        reponse = self.client.get(
            f"{RACINE}{version.document.public_id}/versions/1/consulter/"
        )

        self.assertEqual(reponse.status_code, 200)
        self.assertIn("inline", reponse["Content-Disposition"])
        self.assertEqual(reponse["Content-Type"], "application/pdf")
        self.assertEqual(reponse["X-Content-Type-Options"], "nosniff")
        contenu = lire(reponse)
        self.assertTrue(contenu.startswith(b"%PDF-"))
        self.assertEqual(contenu, PDF)

    def test_consultation_refusee_et_journalisee(self):
        version = self.deposer(rang=4)
        self.client.force_authenticate(self.autre)

        reponse = self.client.get(
            f"{RACINE}{version.document.public_id}/consulter/"
        )

        self.assertEqual(reponse.status_code, 403)
        refus = self.evenements(
            AuditLog.Action.REFUS_ACCES,
            objet_id=str(version.document.public_id),
            utilisateur=self.autre,
            resultat=AuditLog.Resultat.REFUS,
        ).filter(nouvelle_valeur={"action_demandee": "CONSULTER"})
        self.assertTrue(refus.exists())

    def test_consultation_fichier_altere_refusee_et_journalisee(self):
        version = self.deposer()
        fichiers.chemin_absolu(version.fichier_chemin).write_bytes(PDF + b"altere")

        reponse = self.client.get(
            f"{RACINE}{version.document.public_id}/consulter/"
        )

        self.assertEqual(reponse.status_code, 500)
        self.assertTrue(
            self.evenements(
                AuditLog.Action.CONSULTATION,
                objet_id=str(version.document.public_id),
                resultat=AuditLog.Resultat.ECHEC,
            ).exists()
        )

    def test_consultation_format_non_pris_en_charge(self):
        version = self.deposer()
        version.mime = "text/plain"
        version.save(update_fields=["mime"])

        reponse = self.client.get(
            f"{RACINE}{version.document.public_id}/consulter/"
        )

        self.assertEqual(reponse.status_code, 415)
        self.assertTrue(
            self.evenements(
                AuditLog.Action.CONSULTATION,
                objet_id=str(version.document.public_id),
                resultat=AuditLog.Resultat.ECHEC,
            ).exists()
        )

    # -- téléchargement ----------------------------------------------------------

    def test_telechargement_version_courante(self):
        version = self.deposer()
        reponse = self.client.get(f"{RACINE}{version.document.public_id}/fichier/")
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("attachment", reponse["Content-Disposition"])
        self.assertIn("note.pdf", reponse["Content-Disposition"])
        self.assertEqual(reponse["Content-Type"], "application/pdf")
        self.assertEqual(lire(reponse), PDF)
        self.assertEqual(
            self.evenements(
                AuditLog.Action.TELECHARGEMENT,
                objet_id=str(version.document.public_id),
                resultat=AuditLog.Resultat.SUCCES,
            ).count(),
            1,
        )

    def test_telechargement_d_une_version_precise(self):
        version = self.deposer()
        reponse = self.client.get(f"{RACINE}{version.document.public_id}/versions/1/fichier/")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(lire(reponse), PDF)

    def test_telechargement_refuse_et_journalise(self):
        version = self.deposer(rang=4)
        self.client.force_authenticate(self.autre)
        reponse = self.client.get(f"{RACINE}{version.document.public_id}/fichier/")
        self.assertEqual(reponse.status_code, 403)
        refus = self.evenements(
            AuditLog.Action.REFUS_ACCES, objet_id=str(version.document.public_id)
        ).get()
        self.assertEqual(refus.nouvelle_valeur, {"action_demandee": "TELECHARGER"})

    def test_telechargement_confidentiel_refuse_et_journalise(self):
        version = self.deposer(rang=3)
        self.client.force_authenticate(self.autre)

        reponse = self.client.get(
            f"{RACINE}{version.document.public_id}/fichier/"
        )

        self.assertEqual(reponse.status_code, 403)

        refus = self.evenements(
            AuditLog.Action.REFUS_ACCES,
            objet_id=str(version.document.public_id),
            utilisateur=self.autre,
            resultat=AuditLog.Resultat.REFUS,
        ).filter(
            nouvelle_valeur={"action_demandee": "TELECHARGER"}
        )

        self.assertTrue(refus.exists())

    def test_telechargement_fichier_altere(self):
        version = self.deposer()
        fichiers.chemin_absolu(version.fichier_chemin).write_bytes(PDF + b"altere")
        reponse = self.client.get(f"{RACINE}{version.document.public_id}/fichier/")
        self.assertEqual(reponse.status_code, 500)
        self.assertTrue(
            self.evenements(
                AuditLog.Action.TELECHARGEMENT,
                objet_id=str(version.document.public_id),
                resultat=AuditLog.Resultat.ECHEC,
            ).exists()
        )

    def test_telechargement_fichier_absent(self):
        version = self.deposer()
        fichiers.supprimer(version.fichier_chemin)
        reponse = self.client.get(f"{RACINE}{version.document.public_id}/fichier/")
        self.assertEqual(reponse.status_code, 500)

    def test_version_inexistante(self):
        version = self.deposer()
        reponse = self.client.get(f"{RACINE}{version.document.public_id}/versions/9/fichier/")
        self.assertEqual(reponse.status_code, 404)
