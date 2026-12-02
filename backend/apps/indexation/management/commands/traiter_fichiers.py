import time

from django.core.management.base import BaseCommand

from apps.indexation import traitement


class Command(BaseCommand):
    help = "Traite les versions en attente d'indexation (extraction du texte natif)."

    def add_arguments(self, parser):
        parser.add_argument("--limite", type=int, default=20, help="Tâches par passage.")
        parser.add_argument("--boucle", action="store_true", help="Tourne en continu.")
        parser.add_argument("--pause", type=int, default=5, help="Secondes entre deux passages.")

    def handle(self, *args, **options):
        while True:
            nombre = traitement.traiter_en_attente(options["limite"])
            if nombre or not options["boucle"]:
                self.stdout.write(f"Traités : {nombre} tâche(s)")
            if not options["boucle"]:
                break
            time.sleep(options["pause"])
