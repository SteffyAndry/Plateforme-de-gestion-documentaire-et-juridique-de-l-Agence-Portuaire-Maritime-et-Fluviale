from django.contrib import admin

from .models import RelationJuridique, StatutHistorique, TexteJuridique


class StatutHistoriqueInline(admin.TabularInline):
    model = StatutHistorique
    extra = 0
    fk_name = "texte"


class RelationSortanteInline(admin.TabularInline):
    model = RelationJuridique
    fk_name = "texte_source"
    extra = 0


@admin.register(TexteJuridique)
class TexteJuridiqueAdmin(admin.ModelAdmin):
    list_display = ("numero", "type_texte", "titre_officiel", "date_texte", "statut", "date_derniere_verification")
    list_filter = ("type_texte", "statut", "autorite", "domaine", "annee")
    search_fields = ("numero", "titre_officiel", "reference_publication", "source")
    readonly_fields = ("public_id", "annee")
    inlines = [StatutHistoriqueInline, RelationSortanteInline]


@admin.register(StatutHistorique)
class StatutHistoriqueAdmin(admin.ModelAdmin):
    list_display = ("texte", "statut", "date_effet_debut", "date_effet_fin", "valide_par", "date_validation")
    list_filter = ("statut",)


@admin.register(RelationJuridique)
class RelationJuridiqueAdmin(admin.ModelAdmin):
    list_display = ("texte_source", "type_relation", "texte_cible", "date_effet", "valide_par")
    list_filter = ("type_relation",)
