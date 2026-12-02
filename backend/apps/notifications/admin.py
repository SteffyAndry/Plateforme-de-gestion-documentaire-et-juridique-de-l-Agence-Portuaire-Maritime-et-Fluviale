from django.contrib import admin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("destinataire", "type", "message", "lue", "email_envoye", "created_at")
    list_filter = ("type", "lue", "email_envoye")
    search_fields = ("message", "destinataire__username")

    def has_add_permission(self, request):
        return False
