from django.contrib import admin

from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """Consultation seule : le journal ne se modifie ni ne se supprime."""

    list_display = ("rang", "horodatage", "username_snapshot", "action", "objet_type", "objet_id", "ip", "resultat")
    list_filter = ("action", "resultat")
    search_fields = ("username_snapshot", "objet_type", "objet_id", "ip")
    date_hierarchy = "horodatage"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
