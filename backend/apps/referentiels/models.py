from django.db import models


class ReferentielBase(models.Model):
    """Base commune des référentiels configurables (aucune valeur codée en dur)."""

    code = models.CharField(max_length=50, unique=True)
    libelle = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    actif = models.BooleanField(default=True)
    ordre = models.PositiveSmallIntegerField(default=0)

    class Meta:
        abstract = True
        ordering = ["ordre", "libelle"]

    def __str__(self):
        return self.libelle


class TypeTexte(ReferentielBase):
    class Meta(ReferentielBase.Meta):
        db_table = "ref_type_texte"
        verbose_name = "type de texte"
        verbose_name_plural = "types de texte"


class StatutJuridique(ReferentielBase):
    autorise_publication = models.BooleanField(
        default=False,
        help_text="Un texte à ce statut peut apparaître sur le portail public (si validé).",
    )
    est_applicable = models.BooleanField(
        default=False,
        help_text="Un texte à ce statut est considéré comme applicable.",
    )

    class Meta(ReferentielBase.Meta):
        db_table = "ref_statut_juridique"
        verbose_name = "statut juridique"
        verbose_name_plural = "statuts juridiques"


class TypeRelation(ReferentielBase):
    inverse = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Type de relation lu dans l'autre sens (ex. modifie / est modifié par).",
    )
    est_principal = models.BooleanField(
        default=True,
        help_text="Sens enregistré en base. Le sens inverse est déduit à l'affichage.",
    )
    effet_sur_statut = models.BooleanField(
        default=False,
        help_text="Une relation validée de ce type génère une proposition de statut sur le texte cible.",
    )

    class Meta(ReferentielBase.Meta):
        db_table = "ref_type_relation"
        verbose_name = "type de relation"
        verbose_name_plural = "types de relation"


class NiveauConfidentialite(ReferentielBase):
    rang = models.PositiveSmallIntegerField(
        unique=True,
        help_text="1 = le plus ouvert. Plus le rang est élevé, plus l'accès est restreint.",
    )

    class Meta:
        db_table = "ref_niveau_confidentialite"
        ordering = ["rang"]
        verbose_name = "niveau de confidentialité"
        verbose_name_plural = "niveaux de confidentialité"


class Categorie(ReferentielBase):
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="enfants",
    )

    class Meta(ReferentielBase.Meta):
        db_table = "ref_categorie"
        verbose_name = "catégorie"
        verbose_name_plural = "catégories"


class Domaine(ReferentielBase):
    class Meta(ReferentielBase.Meta):
        db_table = "ref_domaine"
        verbose_name = "domaine juridique"
        verbose_name_plural = "domaines juridiques"


class Autorite(ReferentielBase):
    class Meta(ReferentielBase.Meta):
        db_table = "ref_autorite"
        verbose_name = "autorité émettrice"
        verbose_name_plural = "autorités émettrices"


class TypeDocument(ReferentielBase):
    class Meta(ReferentielBase.Meta):
        db_table = "ref_type_document"
        verbose_name = "type de document"
        verbose_name_plural = "types de document"


class Langue(ReferentielBase):
    class Meta(ReferentielBase.Meta):
        db_table = "ref_langue"
        verbose_name = "langue"
        verbose_name_plural = "langues"


class RegleConservation(ReferentielBase):
    class SortFinal(models.TextChoices):
        ARCHIVAGE = "ARCHIVAGE", "Archivage définitif"
        EXAMEN = "EXAMEN", "Examen avant décision"
        DESTRUCTION = "DESTRUCTION", "Destruction"

    duree_mois = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Durée de conservation active en mois. Vide = illimitée.",
    )
    sort_final = models.CharField(
        max_length=20, choices=SortFinal.choices, default=SortFinal.EXAMEN
    )

    class Meta(ReferentielBase.Meta):
        db_table = "ref_regle_conservation"
        verbose_name = "règle de conservation"
        verbose_name_plural = "règles de conservation"
