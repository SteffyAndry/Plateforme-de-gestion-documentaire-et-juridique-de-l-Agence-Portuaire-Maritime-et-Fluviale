from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class Service(models.Model):
    class Niveau(models.TextChoices):
        DIRECTION = "DIRECTION", "Direction"
        SERVICE = "SERVICE", "Service"

    code = models.CharField(max_length=50, unique=True)
    libelle = models.CharField(max_length=255)
    niveau = models.CharField(max_length=20, choices=Niveau.choices)
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="enfants",
    )
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} - {self.libelle}"


class Utilisateur(AbstractUser):
    email = models.EmailField("adresse e-mail", unique=True)
    matricule = models.CharField(max_length=50, blank=True)
    service = models.ForeignKey(
        Service,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="utilisateurs",
    )
    date_expiration = models.DateTimeField(null=True, blank=True)
    mdp_change_le = models.DateTimeField(null=True, blank=True)
    # Empreinte Django du second mot de passe des rôles administrateurs.
    # Ce champ ne doit jamais contenir le mot de passe en clair.
    mot_de_passe_secondaire = models.CharField(
        max_length=128,
        blank=True,
        default="",
        editable=False,
        verbose_name="mot de passe secondaire (haché)",
    )
    # Chemin relatif vers la photo stockee dans le stockage prive.
    photo_profil = models.CharField(
        "photo de profil", max_length=255, blank=True, default=""
    )

    # Date de suppression logique ; les relations historiques sont conservées.
    supprime_le = models.DateTimeField(
        null=True, blank=True, editable=False, db_index=True
    )

    def est_expire(self) -> bool:
        return self.date_expiration is not None and self.date_expiration <= timezone.now()

class AppareilTOTP(models.Model):
    """Second facteur (TOTP) d'un compte administrateur (CDC §22). Le secret est chiffré (mfa.py)."""

    utilisateur = models.OneToOneField(
        Utilisateur, on_delete=models.CASCADE, related_name="appareil_totp"
    )
    secret_chiffre = models.TextField()
    confirme = models.BooleanField(default=False)
    dernier_compteur = models.BigIntegerField(default=0)
    cree_le = models.DateTimeField(default=timezone.now)
    confirme_le = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"TOTP de {self.utilisateur_id} ({'actif' if self.confirme else 'en attente'})"


class CodeSecours(models.Model):
    """Code de secours à usage unique : seule son empreinte (HMAC) est conservée."""

    utilisateur = models.ForeignKey(
        Utilisateur, on_delete=models.CASCADE, related_name="codes_secours"
    )
    empreinte = models.CharField(max_length=64)
    cree_le = models.DateTimeField(default=timezone.now)
    utilise_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["utilisateur", "empreinte"], name="unique_code_secours_par_utilisateur"
            )
        ]