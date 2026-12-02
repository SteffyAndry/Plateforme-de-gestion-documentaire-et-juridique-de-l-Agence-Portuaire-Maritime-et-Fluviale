from django.conf import settings
from django.db import models
from django.db.models import Q


class Notification(models.Model):
    class Type(models.TextChoices):
        DOCUMENT_A_VALIDER = "DOCUMENT_A_VALIDER", "Document à valider"
        DOCUMENT_REJETE = "DOCUMENT_REJETE", "Document rejeté"
        DOCUMENT_PUBLIE = "DOCUMENT_PUBLIE", "Document publié"
        DOCUMENT_RETIRE = "DOCUMENT_RETIRE", "Document retiré"
        DOCUMENT_SUPPRIME = "DOCUMENT_SUPPRIME", "Article supprimé définitivement"
        ECHEANCE = "ECHEANCE", "Échéance"
        ERREUR_OCR = "ERREUR_OCR", "Erreur OCR"
        ECHEC_INDEXATION = "ECHEC_INDEXATION", "Échec d'indexation"
        ECHEC_SAUVEGARDE = "ECHEC_SAUVEGARDE", "Échec de sauvegarde"
        EVENEMENT_SECURITE = "EVENEMENT_SECURITE", "Événement de sécurité"

    destinataire = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="notifications"
    )
    type = models.CharField(max_length=30, choices=Type.choices)
    objet_type = models.CharField(max_length=100, blank=True)
    objet_id = models.CharField(max_length=64, blank=True)
    message = models.TextField()
    lue = models.BooleanField(default=False)
    lue_le = models.DateTimeField(null=True, blank=True)
    email_envoye = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "notification"
        verbose_name_plural = "notifications"
        indexes = [
            models.Index(fields=["destinataire", "lue", "-created_at"], name="notif_destinataire_lue_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(Q(lue=False) & Q(lue_le__isnull=True))
                | (Q(lue=True) & Q(lue_le__isnull=False)),
                name="notification_lue_coherente",
            ),
        ]

    def __str__(self):
        return f"{self.type} pour {self.destinataire_id}"
