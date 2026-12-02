"""Réinitialise le second facteur d'un compte (téléphone perdu) : opération système.

À lancer sur le serveur uniquement :  python manage.py reinitialiser_mfa <identifiant>
Au prochain passage, le compte devra activer un nouvel appareil. L'opération est tracée dans le
journal d'audit (CDC §20, §22).
"""

import getpass

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import AppareilTOTP, CodeSecours, Utilisateur
from apps.audit.models import AuditLog
from apps.audit.services import journaliser


class Command(BaseCommand):
    help = "Supprime le second facteur (TOTP et codes de secours) d'un compte."

    def add_arguments(self, parser):
        parser.add_argument("identifiant")

    def handle(self, *args, **options):
        identifiant = options["identifiant"]
        try:
            utilisateur = Utilisateur.objects.get(username=identifiant)
        except Utilisateur.DoesNotExist:
            raise CommandError(f"Compte introuvable : {identifiant}")
        with transaction.atomic():
            appareils = AppareilTOTP.objects.filter(utilisateur=utilisateur)
            existait = appareils.exists()
            appareils.delete()
            CodeSecours.objects.filter(utilisateur=utilisateur).delete()
            journaliser(
                AuditLog.Action.MODIFICATION,
                objet_type="accounts.appareiltotp",
                objet_id=str(utilisateur.pk),
                username="commande:reinitialiser_mfa",
                nouvelle_valeur={
                    "mfa": "reinitialisation",
                    "compte": identifiant,
                    "operateur_systeme": getpass.getuser(),
                    "appareil_existait": existait,
                },
            )
        self.stdout.write(self.style.SUCCESS(f"Second facteur réinitialisé pour {identifiant}."))