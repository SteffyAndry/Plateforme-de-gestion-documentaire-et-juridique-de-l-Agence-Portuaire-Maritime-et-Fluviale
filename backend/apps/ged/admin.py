from django.contrib import admin

from .models import Document, Dossier, DroitAcces, MotCle, Version


@admin.register(MotCle)
class MotCleAdmin(admin.ModelAdmin):
    search_fields = ("libelle",)


@admin.register(Dossier)
class DossierAdmin(admin.ModelAdmin):
    list_display = ("nom", "parent", "service", "niveau_confidentialite", "etat")
    list_filter = ("etat", "service", "niveau_confidentialite")
    search_fields = ("nom",)
    readonly_fields = ("chemin", "public_id")


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("titre", "type_document", "service", "niveau_confidentialite", "etat_cycle", "date_integration")
    list_filter = ("etat_cycle", "est_juridique", "service", "niveau_confidentialite", "type_document")
    search_fields = ("titre", "reference", "description")
    readonly_fields = ("public_id", "date_integration")
    filter_horizontal = ("mots_cles",)


@admin.register(Version)
class VersionAdmin(admin.ModelAdmin):
    list_display = ("document", "numero", "statut", "auteur", "validateur", "date_validation")
    list_filter = ("statut",)
    search_fields = ("document__titre", "sha256")

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.statut == Version.Statut.VALIDEE:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.statut == Version.Statut.VALIDEE:
            return False
        return super().has_delete_permission(request, obj)


@admin.register(DroitAcces)
class DroitAccesAdmin(admin.ModelAdmin):
    list_display = ("droit", "dossier", "document", "utilisateur", "groupe", "herite", "date_expiration")
    list_filter = ("droit", "herite")
