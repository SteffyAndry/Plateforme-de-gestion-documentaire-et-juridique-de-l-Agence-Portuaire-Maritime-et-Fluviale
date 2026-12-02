from django.conf import settings
from django.db import models
from django.db.models import F


class WorkflowInstance(models.Model):
    class Definition(models.TextChoices):
        JURIDIQUE = "JURIDIQUE", "Workflow juridique"
        GED_STANDARD = "GED_STANDARD", "Workflow GED standard"

    class Etat(models.TextChoices):
        BROUILLON = "BROUILLON", "Brouillon"
        PREPARATION = "PREPARATION", "Préparation"
        VERIFICATION = "VERIFICATION", "Vérification juridique"
        VALIDATION = "VALIDATION", "Validation"
        RETOUR_CORRECTION = "RETOUR_CORRECTION", "Retour pour correction"
        PUBLIE = "PUBLIE", "Publié"
        SUSPENDU = "SUSPENDU", "Suspendu"
        RETIRE = "RETIRE", "Retiré"

    document = models.OneToOneField(
    "ged.Document",
    on_delete=models.PROTECT,
    related_name="workflow",
    null=True,
    blank=True,
)
    document_public_id_snapshot = models.UUIDField(
    null=True,
    blank=True,
    editable=False,
    help_text="Identifiant public conservé lorsque le document est supprimé définitivement.",
)
    definition = models.CharField(
        max_length=30, choices=Definition.choices, default=Definition.JURIDIQUE
    )
    etat = models.CharField(max_length=30, choices=Etat.choices, default=Etat.BROUILLON)
    cree_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="workflows_crees"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "instance de workflow"
        verbose_name_plural = "instances de workflow"
        indexes = [models.Index(fields=["definition", "etat"], name="workflow_def_etat_idx")]

    def __str__(self):
     identifiant = (
        self.document_id
        if self.document_id is not None
        else self.document_public_id_snapshot or "Document détaché"
    )
     return f"{identifiant} : {self.etat}"

class WorkflowTransition(models.Model):
    """Journal des changements d'état. Aucune modification ni suppression possible."""

    instance = models.ForeignKey(
        WorkflowInstance, on_delete=models.PROTECT, related_name="transitions"
    )
    etat_depart = models.CharField(max_length=30, blank=True)
    etat_arrivee = models.CharField(max_length=30)
    acteur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="transitions"
    )
    commentaire = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["instance", "created_at", "id"]
        verbose_name = "transition de workflow"
        verbose_name_plural = "transitions de workflow"
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(etat_depart=F("etat_arrivee")),
                name="transition_etat_different",
            ),
        ]

    def __str__(self):
        return f"{self.etat_depart or '-'} -> {self.etat_arrivee}"
