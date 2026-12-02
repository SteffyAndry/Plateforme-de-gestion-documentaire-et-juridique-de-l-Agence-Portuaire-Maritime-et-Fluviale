from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Service, Utilisateur


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("code", "libelle", "niveau", "parent", "actif")
    list_filter = ("niveau", "actif")
    search_fields = ("code", "libelle")


@admin.register(Utilisateur)
class UtilisateurAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("APMF", {"fields": ("matricule", "service", "date_expiration", "mdp_change_le")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("APMF", {"fields": ("email", "matricule", "service")}),
    )
    list_display = ("username", "email", "service", "is_active", "date_expiration")
    list_filter = ("is_active", "service")