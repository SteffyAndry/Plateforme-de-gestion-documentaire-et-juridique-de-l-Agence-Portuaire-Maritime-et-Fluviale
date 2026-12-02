import uuid

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Func, Q, Value


class TexteJuridique(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    document = models.OneToOneField(
        "ged.Document",
        on_delete=models.PROTECT,
        related_name="texte_juridique",
    )
    type_texte = models.ForeignKey(
        "referentiels.TypeTexte", on_delete=models.PROTECT, related_name="+"
    )
    numero = models.CharField(max_length=100)
    annee = models.PositiveSmallIntegerField(null=True, blank=True)
    titre_officiel = models.CharField(max_length=500)
    objet = models.TextField(blank=True)
    date_texte = models.DateField(null=True, blank=True)
    date_publication = models.DateField(null=True, blank=True)
    date_entree_vigueur = models.DateField(null=True, blank=True)
    autorite = models.ForeignKey(
        "referentiels.Autorite",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    domaine = models.ForeignKey(
        "referentiels.Domaine",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    langue = models.ForeignKey(
        "referentiels.Langue",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    source = models.TextField(blank=True)
    reference_publication = models.CharField(max_length=255, blank=True)
    statut = models.ForeignKey(
        "referentiels.StatutJuridique",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Statut courant, appliqué uniquement après validation du Service juridique.",
    )
    version_originale = models.ForeignKey(
        "ged.Version",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    version_consolidee = models.ForeignKey(
        "ged.Version",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    date_derniere_verification = models.DateField(null=True, blank=True)
    verifie_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="textes_verifies",
    )
    cree_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="textes_crees",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date_texte", "numero"]
        verbose_name = "texte juridique"
        verbose_name_plural = "textes juridiques"
        indexes = [
            models.Index(fields=["type_texte", "annee", "numero"], name="texte_type_annee_numero_idx"),
            models.Index(fields=["statut"], name="texte_statut_idx"),
            models.Index(fields=["date_texte"], name="texte_date_texte_idx"),
            models.Index(fields=["date_entree_vigueur"], name="texte_date_vigueur_idx"),
        ]

    def __str__(self):
        return f"{self.type_texte} n° {self.numero} - {self.titre_officiel}"

    def clean(self):
        super().clean()
        for champ in ("version_originale", "version_consolidee"):
            version = getattr(self, champ)
            if version is not None and version.document_id != self.document_id:
                raise ValidationError(
                    {champ: "Cette version n'appartient pas au document du texte."}
                )

    def save(self, *args, **kwargs):
        if self.annee is None and self.date_texte is not None:
            self.annee = self.date_texte.year
        if self.statut_id is None:
            from apps.referentiels.models import StatutJuridique

            self.statut = StatutJuridique.objects.get(code="non_verifie")
        super().save(*args, **kwargs)


class StatutHistorique(models.Model):
    texte = models.ForeignKey(
        TexteJuridique,
        on_delete=models.PROTECT,
        related_name="historique_statuts",
        null=True,
        blank=True,
    )

    # Identité du texte conservée après détachement de son historique.
    texte_public_id_snapshot = models.UUIDField(
        null=True, blank=True, editable=False
    )
    texte_numero_snapshot = models.CharField(
        max_length=100, null=True, blank=True, editable=False
    )
    texte_titre_snapshot = models.CharField(
        max_length=500, null=True, blank=True, editable=False
    )
    texte_date_snapshot = models.DateField(
        null=True, blank=True, editable=False
    )
    statut = models.ForeignKey(
        "referentiels.StatutJuridique", on_delete=models.PROTECT, related_name="+"
    )
    date_effet_debut = models.DateField()
    date_effet_fin = models.DateField(
        null=True, blank=True, help_text="Vide = sans limite de fin."
    )
    propose_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="statuts_proposes",
    )
    valide_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="statuts_valides",
    )
    date_validation = models.DateTimeField(null=True, blank=True)
    motif = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["texte", "-date_effet_debut"]
        verbose_name = "historique de statut"
        verbose_name_plural = "historique des statuts"
        constraints = [
            models.CheckConstraint(
                condition=Q(date_effet_fin__isnull=True)
                | Q(date_effet_fin__gte=F("date_effet_debut")),
                name="statut_hist_fin_apres_debut",
            ),
            models.CheckConstraint(
                condition=(Q(valide_par__isnull=True) & Q(date_validation__isnull=True))
                | (Q(valide_par__isnull=False) & Q(date_validation__isnull=False)),
                name="statut_hist_validation_complete",
            ),
            ExclusionConstraint(
                name="statut_hist_periodes_validees_sans_chevauchement",
                expressions=[
                    ("texte", RangeOperators.EQUAL),
                    (
                        Func(
                            F("date_effet_debut"),
                            F("date_effet_fin"),
                            Value("[]"),
                            function="daterange",
                            output_field=DateRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=Q(valide_par__isnull=False),
            ),
        ]

    def __str__(self):
        identifiant = (
            self.texte_id
            if self.texte_id is not None
            else self.texte_public_id_snapshot or "Texte détaché"
        )
        return f"{identifiant} : {self.statut} depuis le {self.date_effet_debut}"


class RelationJuridique(models.Model):
    texte_source = models.ForeignKey(
        TexteJuridique, on_delete=models.PROTECT, related_name="relations_sortantes"
    )
    texte_cible = models.ForeignKey(
        TexteJuridique, on_delete=models.PROTECT, related_name="relations_entrantes"
    )
    type_relation = models.ForeignKey(
        "referentiels.TypeRelation", on_delete=models.PROTECT, related_name="+"
    )
    date_effet = models.DateField(null=True, blank=True)
    precision = models.TextField(blank=True)
    cree_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="relations_creees",
    )
    valide_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="relations_validees",
    )
    date_validation = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "relation juridique"
        verbose_name_plural = "relations juridiques"
        constraints = [
            models.CheckConstraint(
                condition=~Q(texte_source=F("texte_cible")),
                name="relation_source_differente_cible",
            ),
            models.CheckConstraint(
                condition=(Q(valide_par__isnull=True) & Q(date_validation__isnull=True))
                | (Q(valide_par__isnull=False) & Q(date_validation__isnull=False)),
                name="relation_validation_complete",
            ),
            models.UniqueConstraint(
                fields=["texte_source", "texte_cible", "type_relation"],
                name="relation_unique",
            ),
        ]

    def __str__(self):
        return f"{self.texte_source_id} {self.type_relation} {self.texte_cible_id}"

    def clean(self):
        super().clean()
        if self.type_relation_id and not self.type_relation.est_principal:
            raise ValidationError(
                {
                    "type_relation": "Enregistrez la relation dans son sens principal ; "
                    "le sens inverse est déduit automatiquement."
                }
            )
