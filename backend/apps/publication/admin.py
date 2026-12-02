from django.contrib import admin

from .models import Publication


@admin.register(Publication)
class PublicationAdmin(admin.ModelAdmin):
    """Lecture seule : les publications sont créées par le workflow, après contrôle."""

    list_display = ("document", "version", "etat", "publie_par", "date_publication", "date_retrait")
    list_filter = ("etat",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
