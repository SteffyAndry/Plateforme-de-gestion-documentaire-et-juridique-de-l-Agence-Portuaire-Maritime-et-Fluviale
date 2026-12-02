"""En-têtes de sécurité et fermeture de /admin/ (CDC §22, §23, §41)."""

from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings

from config.middleware import EntetesSecurite


class EntetesSecuriteTests(TestCase):
    def test_api_publique_porte_tous_les_entetes(self):
        reponse = self.client.get("/api/public/categories/")
        self.assertEqual(reponse.status_code, 200)
        csp = reponse["Content-Security-Policy"]
        self.assertIn("default-src 'none'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn("camera=()", reponse["Permissions-Policy"])
        self.assertEqual(reponse["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertEqual(reponse["X-Content-Type-Options"], "nosniff")
        self.assertEqual(reponse["X-Frame-Options"], "DENY")
        self.assertEqual(reponse["Referrer-Policy"], "same-origin")
        self.assertEqual(reponse["Cross-Origin-Opener-Policy"], "same-origin")
        self.assertIn("no-store", reponse["Cache-Control"])

    def test_entetes_definis_par_la_vue_ne_sont_pas_ecrases(self):
        def vue(request):
            reponse = HttpResponse("{}", content_type="application/json")
            reponse["Cache-Control"] = "private, no-store"
            reponse["Content-Security-Policy"] = "default-src 'self'"
            return reponse

        reponse = EntetesSecurite(vue)(RequestFactory().get("/api/exemple/"))
        self.assertEqual(reponse["Cache-Control"], "private, no-store")
        self.assertEqual(reponse["Content-Security-Policy"], "default-src 'self'")
        self.assertIn("Permissions-Policy", reponse)

    def test_reponse_de_fichier_a_une_csp_allegee(self):
        def vue(request):
            return HttpResponse(b"%PDF-1.4", content_type="application/pdf")

        reponse = EntetesSecurite(vue)(RequestFactory().get("/api/documents/x/telecharger/"))
        csp = reponse["Content-Security-Policy"]
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertNotIn("default-src", csp)

    @override_settings(ADMIN_DJANGO_ACTIVE=False)
    def test_console_admin_fermee(self):
        reponse = self.client.get("/admin/login/")
        self.assertEqual(reponse.status_code, 404)
        self.assertIn("frame-ancestors 'none'", reponse["Content-Security-Policy"])

    @override_settings(ADMIN_DJANGO_ACTIVE=True)
    def test_console_admin_ouverte_si_activee(self):
        reponse = self.client.get("/admin/login/")
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("style-src 'self' 'unsafe-inline'", reponse["Content-Security-Policy"])