from django.contrib import admin

from .models import ContenuIndexe, TraitementFichier


class LectureSeule(admin.ModelAdmin):
    """Données produites par les traitements automatiques, jamais saisies à la main."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ContenuIndexe)
class ContenuIndexeAdmin(LectureSeule):
    list_display = ("version", "ocr_statut", "ocr_qualite", "ocr_moteur", "indexe_le")
    list_filter = ("ocr_statut",)
    exclude = ("search_vector",)


@admin.register(TraitementFichier)
class TraitementFichierAdmin(LectureSeule):
    list_display = ("version", "type", "statut", "tentatives", "debut", "fin")
    list_filter = ("type", "statut")
