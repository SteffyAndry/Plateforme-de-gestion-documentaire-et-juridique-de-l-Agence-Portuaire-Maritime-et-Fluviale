from django.contrib import admin

from . import models


class ReferentielAdmin(admin.ModelAdmin):
    list_display = ("code", "libelle", "actif", "ordre")
    list_filter = ("actif",)
    search_fields = ("code", "libelle")
    ordering = ("ordre", "libelle")


for modele in (
    models.TypeTexte,
    models.Domaine,
    models.Autorite,
    models.TypeDocument,
    models.Langue,
):
    admin.site.register(modele, ReferentielAdmin)


@admin.register(models.StatutJuridique)
class StatutJuridiqueAdmin(ReferentielAdmin):
    list_display = ("code", "libelle", "autorise_publication", "est_applicable", "actif", "ordre")
    list_filter = ("autorise_publication", "est_applicable", "actif")


@admin.register(models.TypeRelation)
class TypeRelationAdmin(ReferentielAdmin):
    list_display = ("code", "libelle", "inverse", "est_principal", "effet_sur_statut", "actif")
    list_filter = ("est_principal", "effet_sur_statut", "actif")


@admin.register(models.NiveauConfidentialite)
class NiveauConfidentialiteAdmin(ReferentielAdmin):
    list_display = ("rang", "code", "libelle", "actif")
    ordering = ("rang",)


@admin.register(models.Categorie)
class CategorieAdmin(ReferentielAdmin):
    list_display = ("code", "libelle", "parent", "actif", "ordre")
    list_filter = ("parent", "actif")


@admin.register(models.RegleConservation)
class RegleConservationAdmin(ReferentielAdmin):
    list_display = ("code", "libelle", "duree_mois", "sort_final", "actif")
    list_filter = ("sort_final", "actif")
