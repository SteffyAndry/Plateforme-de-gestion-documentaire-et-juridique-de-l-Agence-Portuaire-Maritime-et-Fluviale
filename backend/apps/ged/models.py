import uuid

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class MotCle(models.Model):
    libelle = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["libelle"]
        verbose_name = "mot-clé"
        verbose_name_plural = "mots-clés"

    def __str__(self):
        return self.libelle


class Dossier(models.Model):
    class Etat(models.TextChoices):
        ACTIF = "ACTIF", "Actif"
        ARCHIVE = "ARCHIVE", "Archivé"
        SUPPRIME_LOGIQUE = "SUPPRIME_LOGIQUE", "Supprimé (logique)"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nom = models.CharField(max_length=255)
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="enfants",
    )
    service = models.ForeignKey(
        "accounts.Service", on_delete=models.PROTECT, related_name="dossiers"
    )
    chemin = models.CharField(max_length=1000, blank=True, editable=False)
    niveau_confidentialite = models.ForeignKey(
        "referentiels.NiveauConfidentialite",
        on_delete=models.PROTECT,
        related_name="+",
    )
    proprietaire = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="dossiers"
    )
    etat = models.CharField(max_length=20, choices=Etat.choices, default=Etat.ACTIF)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["chemin"]
        constraints = [
            models.UniqueConstraint(
                fields=["service", "parent", "nom"],
                nulls_distinct=False,
                condition=~Q(etat="SUPPRIME_LOGIQUE"),
                name="dossier_nom_unique_par_parent",
            ),
            models.CheckConstraint(
                condition=~Q(parent=F("id")),
                name="dossier_parent_different_de_lui_meme",
            ),
        ]

    def __str__(self):
        return self.nom

    def clean(self):
        super().clean()
        if self.pk and self.parent_id:
            if self.parent_id == self.pk or f"/{self.pk}/" in self.parent.chemin:
                raise ValidationError(
                    "Un dossier ne peut pas être placé dans lui-même ni dans un de ses descendants."
                )

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        chemin = f"{self.parent.chemin}{self.pk}/" if self.parent_id else f"/{self.pk}/"
        if self.chemin != chemin:
            type(self).objects.filter(pk=self.pk).update(chemin=chemin)
            self.chemin = chemin


class Document(models.Model):
    class EtatCycle(models.TextChoices):
        ACTIF = "ACTIF", "Actif"
        ARCHIVE = "ARCHIVE", "Archivé"
        RETIRE = "RETIRE", "Retiré de publication"
        SUPPRIME_LOGIQUE = "SUPPRIME_LOGIQUE", "Supprimé (logique)"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    titre = models.CharField(max_length=500)
    description = models.TextField(blank=True)
    type_document = models.ForeignKey(
        "referentiels.TypeDocument", on_delete=models.PROTECT, related_name="+"
    )
    categorie = models.ForeignKey(
        "referentiels.Categorie",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    service = models.ForeignKey(
        "accounts.Service", on_delete=models.PROTECT, related_name="documents"
    )
    dossier = models.ForeignKey(
        Dossier,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="documents",
    )
    proprietaire = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="documents"
    )
    auteur = models.CharField(max_length=255, blank=True)
    niveau_confidentialite = models.ForeignKey(
        "referentiels.NiveauConfidentialite",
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
    source = models.CharField(max_length=500, blank=True)
    reference = models.CharField(max_length=255, blank=True)
    date_document = models.DateField(null=True, blank=True)
    date_integration = models.DateTimeField(default=timezone.now, editable=False)
    regle_conservation = models.ForeignKey(
        "referentiels.RegleConservation",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    conservation_jusqua = models.DateField(null=True, blank=True)
    etat_cycle = models.CharField(
        max_length=20, choices=EtatCycle.choices, default=EtatCycle.ACTIF
    )
    est_juridique = models.BooleanField(default=False)
    version_courante = models.ForeignKey(
        "ged.Version",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    mots_cles = models.ManyToManyField(MotCle, blank=True, related_name="documents")
    metadonnees_ext = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date_integration"]
        indexes = [
            models.Index(fields=["reference"], name="document_reference_idx"),
            models.Index(fields=["etat_cycle"], name="document_etat_cycle_idx"),
            models.Index(fields=["service", "etat_cycle"], name="document_service_etat_idx"),
        ]

    def __str__(self):
        return self.titre


class Version(models.Model):
    class Statut(models.TextChoices):
        BROUILLON = "BROUILLON", "Brouillon"
        SOUMISE = "SOUMISE", "Soumise"
        VALIDEE = "VALIDEE", "Validée"
        REJETEE = "REJETEE", "Rejetée"

    document = models.ForeignKey(
        Document, on_delete=models.PROTECT, related_name="versions"
    )
    numero = models.PositiveIntegerField()
    fichier_chemin = models.CharField(max_length=500)
    nom_original = models.CharField(max_length=255)
    mime = models.CharField(max_length=127)
    taille_octets = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    auteur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="versions_creees"
    )
    motif = models.TextField(blank=True)
    statut = models.CharField(
        max_length=20, choices=Statut.choices, default=Statut.BROUILLON
    )
    date_validation = models.DateTimeField(null=True, blank=True)
    validateur = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="versions_validees",
    )
    est_original = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["document", "numero"]
        constraints = [
            models.UniqueConstraint(
                fields=["document", "numero"], name="version_numero_unique_par_document"
            ),
            models.CheckConstraint(
                condition=Q(numero__gte=1), name="version_numero_positif"
            ),
            models.CheckConstraint(
                condition=Q(sha256__regex=r"^[0-9a-f]{64}$"),
                name="version_sha256_valide",
            ),
            models.CheckConstraint(
                condition=~Q(statut="VALIDEE")
                | (Q(date_validation__isnull=False) & Q(validateur__isnull=False)),
                name="version_validee_a_validateur_et_date",
            ),
        ]

    def __str__(self):
        return f"{self.document_id} v{self.numero}"


class DroitAcces(models.Model):
    class Droit(models.TextChoices):
        LECTURE = "LECTURE", "Lecture"
        TELECHARGEMENT = "TELECHARGEMENT", "Téléchargement"
        ECRITURE = "ECRITURE", "Écriture"
        GESTION = "GESTION", "Gestion des droits"

    dossier = models.ForeignKey(
        Dossier, null=True, blank=True, on_delete=models.PROTECT, related_name="droits"
    )
    document = models.ForeignKey(
        Document, null=True, blank=True, on_delete=models.PROTECT, related_name="droits"
    )
    utilisateur = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="droits_acces",
    )
    groupe = models.ForeignKey(
        Group, null=True, blank=True, on_delete=models.PROTECT, related_name="droits_acces"
    )
    droit = models.CharField(max_length=20, choices=Droit.choices)
    herite = models.BooleanField(
        default=True,
        help_text="Pour un dossier : le droit s'applique aux sous-dossiers et documents.",
    )
    date_expiration = models.DateTimeField(null=True, blank=True)
    accorde_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="droits_accordes",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "droit d'accès"
        verbose_name_plural = "droits d'accès"
        constraints = [
            models.CheckConstraint(
                condition=(Q(dossier__isnull=False) & Q(document__isnull=True))
                | (Q(dossier__isnull=True) & Q(document__isnull=False)),
                name="droit_acces_une_seule_cible",
            ),
            models.CheckConstraint(
                condition=(Q(utilisateur__isnull=False) & Q(groupe__isnull=True))
                | (Q(utilisateur__isnull=True) & Q(groupe__isnull=False)),
                name="droit_acces_un_seul_beneficiaire",
            ),
            models.UniqueConstraint(
                fields=["dossier", "document", "utilisateur", "groupe", "droit"],
                nulls_distinct=False,
                name="droit_acces_unique",
            ),
        ]

    def __str__(self):
        cible = self.dossier or self.document
        sujet = self.utilisateur or self.groupe
        return f"{self.droit} : {sujet} sur {cible}"

class FichierPurgeEnAttente(models.Model):
    """
    File interne de nettoyage des fichiers après suppression définitive.

    Aucun lien FK vers Document : le document a déjà été supprimé
    lorsque le nettoyage physique est effectué.
    """

    document_public_id = models.UUIDField(db_index=True)

    chemin = models.CharField(
        max_length=500,
        unique=True,
    )

    sha256 = models.CharField(max_length=64)

    tentatives = models.PositiveIntegerField(default=0)

    derniere_erreur = models.TextField(blank=True)

    cree_le = models.DateTimeField(auto_now_add=True)

    dernier_essai = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        db_table = "ged_fichier_purge_attente"
        ordering = ["cree_le", "id"]
        verbose_name = "fichier en attente de purge"
        verbose_name_plural = "fichiers en attente de purge"

    def __str__(self):
        return f"{self.document_public_id} — tentative {self.tentatives}"