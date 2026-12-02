from django.conf import settings
from django.db import models
from django.utils import timezone


class AuditLog(models.Model):
    """Journal d'audit en ajout seul.

    Protégé dans PostgreSQL : aucune modification, suppression ni TRUNCATE possible.
    Chaque ligne est chaînée à la précédente par un hachage SHA-256 calculé par le serveur
    (rang, hash_precedent et hash_courant sont imposés par un trigger : toute valeur fournie est ignorée).
    """

    class Action(models.TextChoices):
        CONNEXION = "CONNEXION", "Connexion"
        DECONNEXION = "DECONNEXION", "Déconnexion"
        ECHEC_CONNEXION = "ECHEC_CONNEXION", "Échec de connexion"
        CREATION = "CREATION", "Création"
        MODIFICATION = "MODIFICATION", "Modification"
        SUPPRESSION_LOGIQUE = "SUPPRESSION_LOGIQUE", "Suppression logique"
        SUPPRESSION_DEFINITIVE = "SUPPRESSION_DEFINITIVE", "Suppression définitive"
        CONSULTATION = "CONSULTATION", "Consultation"
        TELECHARGEMENT = "TELECHARGEMENT", "Téléchargement"
        DEPOT = "DEPOT", "Dépôt"
        VALIDATION = "VALIDATION", "Validation"
        REJET = "REJET", "Rejet"
        PUBLICATION = "PUBLICATION", "Publication"
        RETRAIT_PUBLICATION = "RETRAIT_PUBLICATION", "Retrait de publication"
        MODIFICATION_PERMISSIONS = "MODIFICATION_PERMISSIONS", "Modification des permissions"
        CHANGEMENT_STATUT = "CHANGEMENT_STATUT", "Changement de statut juridique"
        MODIFICATION_METADONNEES = "MODIFICATION_METADONNEES", "Modification des métadonnées"
        REFUS_ACCES = "REFUS_ACCES", "Accès refusé"

    class Resultat(models.TextChoices):
        SUCCES = "SUCCES", "Succès"
        ECHEC = "ECHEC", "Échec"
        REFUS = "REFUS", "Refus"

    rang = models.PositiveBigIntegerField(unique=True, editable=False, default=0)
    horodatage = models.DateTimeField(default=timezone.now)
    utilisateur = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="evenements_audit",
    )
    username_snapshot = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=50, choices=Action.choices)
    objet_type = models.CharField(max_length=100, blank=True)
    objet_id = models.CharField(max_length=64, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)
    resultat = models.CharField(
        max_length=10, choices=Resultat.choices, default=Resultat.SUCCES
    )
    ancienne_valeur = models.JSONField(null=True, blank=True)
    nouvelle_valeur = models.JSONField(null=True, blank=True)
    hash_precedent = models.CharField(max_length=64, blank=True, editable=False)
    hash_courant = models.CharField(max_length=64, blank=True, editable=False)

    class Meta:
        ordering = ["-rang"]
        verbose_name = "événement d'audit"
        verbose_name_plural = "journal d'audit"
        indexes = [
            models.Index(fields=["horodatage"], name="audit_horodatage_idx"),
            models.Index(fields=["utilisateur", "horodatage"], name="audit_utilisateur_date_idx"),
            models.Index(fields=["objet_type", "objet_id"], name="audit_objet_idx"),
            models.Index(fields=["action", "horodatage"], name="audit_action_date_idx"),
        ]

    def __str__(self):
        return f"#{self.rang} {self.action} {self.objet_type} {self.objet_id}".strip()

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionError("Le journal d'audit est en ajout seul.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Le journal d'audit est en ajout seul.")
