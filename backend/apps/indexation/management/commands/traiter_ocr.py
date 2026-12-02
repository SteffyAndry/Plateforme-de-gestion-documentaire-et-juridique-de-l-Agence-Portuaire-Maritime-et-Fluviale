import time

from django.core.management.base import BaseCommand, CommandError

from apps.indexation import ocr, traitement


class Command(BaseCommand):
    help = "Traite les tâches OCR en attente (Tesseract) : PDF numérisés et images."

    def add_arguments(self, parser):
        parser.add_argument("--limite", type=int, default=5, help="Tâches par passage.")
        parser.add_argument("--boucle", action="store_true", help="Tourne en continu.")
        parser.add_argument("--pause", type=int, default=10, help="Secondes entre deux passages.")

    def handle(self, *args, **options):
        if not ocr.disponible():
            raise CommandError(
                "Tesseract est introuvable : vérifie JDOC_TESSERACT dans le fichier .env."
            )
        while True:
            nombre = traitement.traiter_ocr_en_attente(options["limite"])
            if nombre or not options["boucle"]:
                self.stdout.write(f"OCR traités : {nombre} tâche(s)")
            if not options["boucle"]:
                break
            time.sleep(options["pause"])
