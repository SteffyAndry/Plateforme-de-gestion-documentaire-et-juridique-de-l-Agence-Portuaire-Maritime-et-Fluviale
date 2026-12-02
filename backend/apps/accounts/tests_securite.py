"""Tests de sécurité automatisés (CDC §23, §40, §41, §43).

Point de vue d'un attaquant : accès sans droit, élévation de privilèges, contournement par
adresse directe, injection, XSS, CSRF, upload dangereux, portail public, configuration.
Les statuts 403 et 404 sont tous deux des refus ; 401 et 403 le sont pour un visiteur anonyme.
"""

import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts import roles
from apps.accounts.models import Service, Utilisateur
from apps.audit.models import AuditLog
from apps.ged import fichiers
from apps.ged.models import Document
from apps.referentiels.models import NiveauConfidentialite, StatutJuridique, TypeDocument

MOT_DE_PASSE = "Mot-de-passe-de-test-123"
REFUS = (403, 404)
REFUS_ANONYME = (401, 403)


def _compte(nom, role, service=None):
    utilisateur = Utilisateur.objects.create_user(nom, f"{nom}@example.test", MOT_DE_PASSE)
    if service is not None:
        utilisateur.service = service
        utilisateur.save(update_fields=["service"])
    if role:
        roles.attribuer_role(utilisateur, role)
    return utilisateur


def _client(utilisateur=None, **options):
    client = APIClient(**options)
    client.raise_request_exception = False
    if utilisateur is not None:
        client.force_login(utilisateur)
    return client


class BaseSecurite(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.service_a = Service.objects.create(code="SEC-A", libelle="Service A", niveau="SERVICE")
        cls.service_b = Service.objects.create(code="SEC-B", libelle="Service B", niveau="SERVICE")
        cls.agent = _compte("sec_agent", roles.AGENT_APMF, cls.service_a)
        cls.intrus = _compte("sec_intrus", roles.AGENT_APMF, cls.service_b)
        cls.juridique = _compte("sec_juridique", roles.AGENT_JURIDIQUE, cls.service_a)
        cls.admin = _compte("sec_admin", roles.ADMIN_APPLICATIF)
        cls.niveaux = {
            code: NiveauConfidentialite.objects.get(code=code)
            for code in ("public", "interne", "restreint")
        }
        cls.type_doc = TypeDocument.objects.get(code="note")

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def creer_document(self, titre, niveau, proprietaire=None):
        return Document.objects.create(
            titre=titre,
            type_document=self.type_doc,
            service=self.service_a,
            proprietaire=proprietaire or self.agent,
            niveau_confidentialite=self.niveaux[niveau],
        )


class AccesDocumentsTests(BaseSecurite):
    def test_visiteur_anonyme_refuse_sur_toutes_les_routes_documents(self):
        document = self.creer_document("Note interne", "interne")
        client = _client()
        base = f"/api/documents/{document.public_id}/"
        for url in ("/api/documents/", base, base + "fichier/", base + "versions/",
                    base + "versions/1/fichier/", base + "workflow/", base + "juridique/"):
            with self.subTest(url=url):
                self.assertIn(client.get(url).status_code, REFUS_ANONYME)

    def test_document_restreint_inaccessible_a_un_autre_agent_meme_avec_l_adresse(self):
        document = self.creer_document("Dossier-restreint-secret", "restreint")
        base = f"/api/documents/{document.public_id}/"
        client = _client(self.intrus)
        for url in (base, base + "fichier/", base + "versions/", base + "versions/1/fichier/"):
            with self.subTest(url=url):
                self.assertIn(client.get(url).status_code, REFUS)
        liste = client.get("/api/documents/")
        self.assertEqual(liste.status_code, 200)
        contenu = liste.content.decode()
        self.assertNotIn("Dossier-restreint-secret", contenu)
        self.assertNotIn(str(document.public_id), contenu)

    def test_le_proprietaire_lit_son_document(self):
        """Garde-fou : sans lui, les refus ci-dessus pourraient venir d'un refus général."""
        document = self.creer_document("Mon-document", "restreint")
        reponse = _client(self.agent).get(f"/api/documents/{document.public_id}/")
        self.assertEqual(reponse.status_code, 200)

    def test_adresses_de_stockage_inexistantes(self):
        client = _client(self.agent)
        for url in ("/stockage/originals/2026/10/x", "/media/x.pdf", "/static/x", "/originals/x"):
            with self.subTest(url=url):
                self.assertEqual(client.get(url).status_code, 404)


class PortailPublicTests(BaseSecurite):
    def test_document_non_publie_jamais_expose(self):
        document = self.creer_document("Titre-non-publie-xyz", "public")
        client = _client()
        base = f"/api/public/documents/{document.public_id}/"
        self.assertEqual(client.get(base).status_code, 404)
        self.assertEqual(client.get(base + "fichier/").status_code, 404)
        for url in ("/api/public/recherche/?q=Titre-non-publie-xyz", "/api/public/recents/",
                    "/api/public/categories/"):
            with self.subTest(url=url):
                reponse = client.get(url)
                self.assertEqual(reponse.status_code, 200)
                self.assertNotIn("Titre-non-publie-xyz", reponse.content.decode())
                self.assertNotIn(str(document.public_id), reponse.content.decode())

    def test_document_interne_non_publie_introuvable_sur_le_portail(self):
        document = self.creer_document("Interne-secret", "interne")
        reponse = _client().get(f"/api/public/documents/{document.public_id}/")
        self.assertEqual(reponse.status_code, 404)


class PrivilegesTests(BaseSecurite):
    def test_agent_refuse_sur_l_administration_des_utilisateurs_et_refus_audite(self):
        client = _client(self.agent)
        self.assertEqual(client.get("/api/admin/utilisateurs/").status_code, 403)
        self.assertEqual(client.post("/api/admin/utilisateurs/", {}, format="json").status_code, 403)
        self.assertTrue(
            AuditLog.objects.filter(
                action=AuditLog.Action.REFUS_ACCES, username_snapshot="sec_agent"
            ).exists()
        )

    def test_agent_ne_peut_pas_s_attribuer_un_role(self):
        client = _client(self.agent)
        url = f"/api/admin/utilisateurs/{self.agent.pk}/roles/"
        statuts = []
        for methode in ("post", "put", "patch"):
            statuts.append(getattr(client, methode)(url, {"roles": [roles.ADMIN_APPLICATIF]}, format="json").status_code)
        self.assertIn(403, statuts)
        self.assertNotIn(200, statuts)
        self.assertEqual(roles.roles_de(self.agent), {roles.AGENT_APMF})

    def test_agent_refuse_sur_les_referentiels_l_audit_et_l_export(self):
        client = _client(self.agent)
        for url in ("/api/referentiels/", "/api/referentiels/statuts/", "/api/audit/",
                    "/api/audit/export/", "/api/qualite/"):
            with self.subTest(url=url):
                self.assertEqual(client.get(url).status_code, 403)

    def test_agent_refuse_sur_la_verification_du_journal_d_audit(self):
        reponse = _client(self.agent).post("/api/audit/verifier/", {}, format="json")
        self.assertEqual(reponse.status_code, 403)

    def test_agent_juridique_lit_les_referentiels_mais_ne_modifie_pas_les_statuts(self):
        client = _client(self.juridique)
        self.assertEqual(client.get("/api/referentiels/statuts/").status_code, 200)
        statut = StatutJuridique.objects.get(code="projet")
        reponse = client.patch(
            f"/api/referentiels/statuts/{statut.pk}/", {"autorise_publication": True}, format="json"
        )
        self.assertEqual(reponse.status_code, 403)
        statut.refresh_from_db()
        self.assertFalse(statut.autorise_publication)

    def test_administrateur_applicatif_refuse_sur_le_circuit_de_validation(self):
        document = self.creer_document("Texte", "interne")
        reponse = _client(self.admin).post(
            f"/api/documents/{document.public_id}/workflow/publier/", {}, format="json"
        )
        self.assertIn(reponse.status_code, REFUS)


class CsrfEtSessionTests(BaseSecurite):
    def test_requete_authentifiee_sans_jeton_csrf_refusee(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.agent)
        reponse = client.post("/api/auth/logout/")
        self.assertEqual(reponse.status_code, 403)
        # La session n'a pas été fermée par la requête refusée.
        self.assertEqual(client.get("/api/auth/moi/").status_code, 200)

    def test_cookies_de_session_et_csrf(self):
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertEqual(settings.SESSION_COOKIE_SAMESITE, "Lax")
        self.assertEqual(settings.CSRF_COOKIE_SAMESITE, "Lax")

    def test_connexion_ne_revele_pas_l_existence_d_un_compte(self):
        client = _client()
        inconnu = client.post("/api/auth/login/", {"username": "n_existe_pas", "password": "x"}, format="json")
        faux_mdp = client.post("/api/auth/login/", {"username": "sec_agent", "password": "mauvais"}, format="json")
        self.assertEqual(inconnu.status_code, faux_mdp.status_code)
        self.assertEqual(inconnu.json(), faux_mdp.json())

    def test_politique_de_mot_de_passe(self):
        for faible in ("Ab1", "1234", "aaaaaaaa", "abab"):
            with self.assertRaises(ValidationError):
                validate_password(faible)

        validate_password("Ab1!")
        validate_password("Az7!mQ2#pL9x")

        with self.assertRaises(ValidationError):
            validate_password("Az7!mQ2#pL9xT")
    def test_debug_desactive(self):
        self.assertFalse(settings.DEBUG)


CHARGES_INJECTION = [
    "' OR '1'='1",
    "'; DROP TABLE ged_document; --",
    "\" OR \"\"=\"",
    "') UNION SELECT null,null--",
    "%", "_", "\\", "{{7*7}}", "<script>alert(1)</script>",
    "a\x00b", "A" * 5000, "ａ' OR 1=1 --",
]


class InjectionEtXssTests(BaseSecurite):
    def test_recherche_interne_et_publique_resistent_aux_injections(self):
        self.creer_document("Document de reference", "interne")
        avant = Document.objects.count()
        interne = _client(self.agent)
        public = _client()
        for charge in CHARGES_INJECTION:
            for client, url in ((interne, "/api/recherche/"), (public, "/api/public/recherche/")):
                with self.subTest(url=url, charge=charge[:30]):
                    reponse = client.get(url, {"q": charge})
                    self.assertIn(reponse.status_code, (200, 400))
        self.assertEqual(Document.objects.count(), avant)

    def test_contenu_html_stocke_tel_quel_et_servi_en_json_inerte(self):
        titre = "<img src=x onerror=alert(1)>"
        document = self.creer_document(titre, "interne")
        reponse = _client(self.agent).get(f"/api/documents/{document.public_id}/")
        self.assertEqual(reponse.status_code, 200)
        self.assertTrue(reponse["Content-Type"].startswith("application/json"))
        self.assertEqual(reponse["X-Content-Type-Options"], "nosniff")
        self.assertIn("default-src 'none'", reponse["Content-Security-Policy"])
        self.assertIn("onerror", reponse.content.decode())


class UploadTests(TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)
        reglage = override_settings(STOCKAGE_ROOT=Path(self.dossier.name))
        reglage.enable()
        self.addCleanup(reglage.disable)

    def test_extension_executable_refusee(self):
        for nom in ("malware.exe", "script.ps1", "page.html", "facture.pdf.exe"):
            with self.subTest(nom=nom):
                with self.assertRaises(fichiers.FichierRefuse):
                    fichiers.recevoir(SimpleUploadedFile(nom, b"MZ\x90\x00\x03\x00\x00\x00"))

    def test_contenu_qui_ne_correspond_pas_a_l_extension_refuse(self):
        with self.assertRaises(fichiers.FichierRefuse):
            fichiers.recevoir(SimpleUploadedFile("faux.pdf", b"ceci n'est pas un pdf"))

    def test_nom_de_fichier_sans_chemin(self):
        for nom in ("../../etc/passwd", "..\\..\\evil.pdf", "a/b/c.pdf", "C:\\Windows\\x.pdf"):
            with self.subTest(nom=nom):
                propre = fichiers.nettoyer_nom(nom)
                self.assertNotIn("/", propre)
                self.assertNotIn("\\", propre)
                self.assertFalse(propre.startswith(".."))