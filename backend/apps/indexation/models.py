from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField
from django.db import models
from django.db.models import F, Q


class ContenuIndexe(models.Model):
    """Texte d'une version de document, utilisé pour la recherche plein texte.

    Le texte OCR est une couche de recherche : il ne modifie jamais le fichier original.
    Le champ search_vector est calculé par un trigger PostgreSQL.
    """

    class OcrStatut(models.TextChoices):
        NON_APPLICABLE = "NA", "Non applicable"
        EN_ATTENTE = "EN_ATTENTE", "En attente"
        OK = "OK", "Réussi"
        ECHEC = "ECHEC", "Échec"

    version = models.OneToOneField(
        "ged.Version", on_delete=models.CASCADE, related_name="contenu_indexe"
    )
    texte_natif = models.TextField(blank=True)
    texte_ocr = models.TextField(blank=True)
    ocr_statut = models.CharField(
        max_length=20, choices=OcrStatut.choices, default=OcrStatut.NON_APPLICABLE
    )
    ocr_qualite = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Qualité estimée de l'OCR, de 0 à 100.",
    )
    ocr_moteur = models.CharField(max_length=100, blank=True)
    search_vector = SearchVectorField(null=True, editable=False)
    indexe_le = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "contenu indexé"
        verbose_name_plural = "contenus indexés"
        indexes = [GinIndex(fields=["search_vector"], name="contenu_search_vector_gin")]
        constraints = [
            models.CheckConstraint(
                condition=Q(ocr_qualite__isnull=True)
                | (Q(ocr_qualite__gte=0) & Q(ocr_qualite__lte=100)),
                name="contenu_ocr_qualite_0_100",
            ),
            models.CheckConstraint(
                condition=~Q(ocr_statut="OK") | Q(ocr_qualite__isnull=False),
                name="contenu_ocr_ok_a_une_qualite",
            ),
        ]

    def __str__(self):
        return f"Contenu de la version {self.version_id}"


class TraitementFichier(models.Model):
    """Suivi des traitements asynchrones d'une version (antivirus, empreinte, OCR, indexation)."""

    class Type(models.TextChoices):
        ANTIVIRUS = "SCAN_AV", "Analyse antivirus"
        EMPREINTE = "HASH", "Calcul d'empreinte"
        OCR = "OCR", "OCR"
        INDEXATION = "INDEX", "Indexation"

    class Statut(models.TextChoices):
        EN_ATTENTE = "EN_ATTENTE", "En attente"
        EN_COURS = "EN_COURS", "En cours"
        OK = "OK", "Réussi"
        ECHEC = "ECHEC", "Échec"

    version = models.ForeignKey(
        "ged.Version", on_delete=models.CASCADE, related_name="traitements"
    )
    type = models.CharField(max_length=20, choices=Type.choices)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.EN_ATTENTE)
    tentatives = models.PositiveSmallIntegerField(default=0)
    erreur = models.TextField(blank=True)
    debut = models.DateTimeField(null=True, blank=True)
    fin = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "traitement de fichier"
        verbose_name_plural = "traitements de fichiers"
        indexes = [
            models.Index(fields=["statut", "type"], name="traitement_statut_type_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(debut__isnull=True) | Q(fin__isnull=True) | Q(fin__gte=F("debut")),
                name="traitement_fin_apres_debut",
            ),
        ]

    def __str__(self):
        return f"{self.type} v{self.version_id} : {self.statut}"
