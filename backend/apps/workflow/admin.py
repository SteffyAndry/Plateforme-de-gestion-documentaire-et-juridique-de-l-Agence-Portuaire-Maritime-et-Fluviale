from django.contrib import admin

from .models import WorkflowInstance, WorkflowTransition


class LectureSeule(admin.ModelAdmin):
    """Ces données sont créées par l'application (workflow), jamais saisies à la main."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(WorkflowInstance)
class WorkflowInstanceAdmin(LectureSeule):
    list_display = ("document", "definition", "etat", "cree_par", "updated_at")
    list_filter = ("definition", "etat")


@admin.register(WorkflowTransition)
class WorkflowTransitionAdmin(LectureSeule):
    list_display = ("instance", "etat_depart", "etat_arrivee", "acteur", "created_at")
    list_filter = ("etat_arrivee",)
