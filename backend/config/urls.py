from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/", include("apps.accounts.api_urls")),
    path("api/admin/", include("apps.accounts.admin_urls")),
    path("api/documents/", include("apps.ged.api_urls")),
    path("api/documents/", include("apps.workflow.api_urls")),
    path("api/documents/", include("apps.juridique.api_urls")),
    path("api/juridique/", include("apps.juridique.textes_urls")),
    path("api/ia/", include("apps.ia.urls")),
    path("api/workflow/", include("apps.workflow.file_urls")),
    path("api/notifications/", include("apps.notifications.api_urls")),
    path("api/audit/", include("apps.audit.api_urls")),
    path("api/qualite/", include("apps.qualite.api_urls")),
    path("api/referentiels/", include("apps.referentiels.api_urls")),
    path("api/recherche/", include("apps.recherche.api_urls")),
    path("api/public/", include("apps.recherche.public_urls")),
    path("api/interne/", include("apps.tableau.api_urls")),
]

handler404 = "config.erreurs.introuvable"
handler500 = "config.erreurs.erreur_500"
