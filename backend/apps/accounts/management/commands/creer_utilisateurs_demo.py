from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.accounts import roles
from apps.accounts.models import Service, Utilisateur

COMPTES = [
    ("admin_sys", "Administrateur système", roles.ADMIN_SYSTEME),
    ("admin_app", "Administrateur applicatif", roles.ADMIN_APPLICATIF),
    ("agent_jur", "Agent juridique", roles.AGENT_JURIDIQUE),
    ("resp_jur", "Responsable du Service juridique", roles.RESPONSABLE_JURIDIQUE),
    ("agent_apmf", "Agent APMF", roles.AGENT_APMF),
]


class Command(BaseCommand):
    help = "Crée un compte de démonstration par rôle (développement uniquement)."

    def add_arguments(self, parser):
        parser.add_argument("--mot-de-passe", required=True, help="Mot de passe commun aux comptes de démonstration.")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Cette commande est réservée au développement (DEBUG=True).")

        service, _ = Service.objects.get_or_create(
            code="SJ",
            defaults={"libelle": "Service juridique", "niveau": Service.Niveau.SERVICE},
        )
        for identifiant, libelle, role in COMPTES:
            utilisateur, cree = Utilisateur.objects.get_or_create(
                username=identifiant,
                defaults={
                    "email": f"{identifiant}@apmf.local",
                    "first_name": libelle,
                    "service": service,
                },
            )
            if cree:
                utilisateur.set_password(options["mot_de_passe"])
                utilisateur.save()
            roles.attribuer_role(utilisateur, role)
            etat = "créé" if cree else "existant"
            self.stdout.write(f"{identifiant} ({libelle}) : {etat}")
