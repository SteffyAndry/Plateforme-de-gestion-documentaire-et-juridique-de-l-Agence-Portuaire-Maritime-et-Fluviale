from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Publication(models.Model):
    """Historique des publications d'un document sur le portail public.

    La validité juridique (statut du texte) et la publication sont deux choses distinctes :
    publier ne modifie jamais le statut juridique.
    """

    class Etat(models.TextChoices):
        PUBLIE = "PUBLIE", "Publié"
        SUSPENDU = "SUSPENDU", "Suspendu"
        RETIRE = "RETIRE", "Retiré"

    document = models.ForeignKey(
        "ged.Document",
        on_delete=models.PROTECT,
        related_name="publications",
        null=True,
        blank=True,
    )
    version = models.ForeignKey(
        "ged.Version",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )

    # Snapshots conservés après détachement d'une publication retirée.
    document_public_id_snapshot = models.UUIDField(
        null=True, blank=True, editable=False
    )
    document_titre_snapshot = models.CharField(
        max_length=500, null=True, blank=True, editable=False
    )
    document_reference_snapshot = models.CharField(
        max_length=255, null=True, blank=True, editable=False
    )
    version_numero_snapshot = models.PositiveIntegerField(
        null=True, blank=True, editable=False
    )
    version_nom_original_snapshot = models.CharField(
        max_length=255, null=True, blank=True, editable=False
    )
    version_mime_snapshot = models.CharField(
        max_length=127, null=True, blank=True, editable=False
    )
    version_sha256_snapshot = models.CharField(
        max_length=64, null=True, blank=True, editable=False
    )
    version_taille_octets_snapshot = models.PositiveBigIntegerField(
        null=True, blank=True, editable=False
    )
    etat = models.CharField(max_length=20, choices=Etat.choices, default=Etat.PUBLIE)
    publie_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="publications"
    )
    date_publication = models.DateTimeField(default=timezone.now)
    retire_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="retraits_publication",
    )
    date_retrait = models.DateTimeField(null=True, blank=True)
    motif_retrait = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date_publication"]
        indexes = [models.Index(fields=["etat"], name="publication_etat_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=["document"],
                condition=Q(etat__in=["PUBLIE", "SUSPENDU"]),
                name="publication_une_seule_active_par_document",
            ),
            models.CheckConstraint(
                condition=~Q(etat__in=["SUSPENDU", "RETIRE"])
                | (
                    Q(retire_par__isnull=False)
                    & Q(date_retrait__isnull=False)
                    & ~Q(motif_retrait="")
                ),
                name="publication_retrait_complet",
            ),
        ]

    def __str__(self):
        identifiant = (
            self.document_id
            if self.document_id is not None
            else self.document_public_id_snapshot or "Document détaché"
        )
        return f"{identifiant} : {self.etat}"
