import logging
import os
import threading

from django.contrib.staticfiles.management.commands.runserver import Command as DjangoRunserverCommand
from django.db import close_old_connections, connections

logger = logging.getLogger(__name__)


def _boucle_traitement(nom, fonction, arret):
    print(f"[JDoc APMF] Worker {nom} actif.", flush=True)

    while not arret.is_set():
        nombre = 0
        try:
            close_old_connections()
            nombre = fonction(limite=20)

            if nombre:
                print(
                    f"[JDoc APMF] {nom} : {nombre} tâche(s) traitée(s).",
                    flush=True,
                )

        except Exception:
            logger.exception("[JDoc APMF] Erreur du worker %s", nom)

        finally:
            try:
                connections.close_all()
            except Exception:
                logger.exception(
                    "[JDoc APMF] Erreur de fermeture DB du worker %s", nom
                )

        arret.wait(2 if nombre == 0 else 1)


class Command(DjangoRunserverCommand):
    help = "Lance le serveur de développement JDoc APMF et ses workers d'indexation/OCR."

    def inner_run(self, *args, **options):
        # Avec le rechargement Django, ne lancer les workers que dans
        # le processus enfant qui sert réellement l'application.
        use_reloader = options.get("use_reloader", False)
        processus_enfant = os.environ.get("RUN_MAIN") == "true"

        if use_reloader and not processus_enfant:
            return super().inner_run(*args, **options)

        from apps.indexation import traitement

        arret = threading.Event()

        workers = [
            threading.Thread(
                target=_boucle_traitement,
                args=("INDEXATION", traitement.traiter_en_attente, arret),
                name="jdoc-indexation",
                daemon=True,
            ),
            threading.Thread(
                target=_boucle_traitement,
                args=("OCR", traitement.traiter_ocr_en_attente, arret),
                name="jdoc-ocr",
                daemon=True,
            ),
        ]

        for worker in workers:
            worker.start()

        try:
            return super().inner_run(*args, **options)
        finally:
            print("[JDoc APMF] Arrêt des workers...", flush=True)
            arret.set()

            for worker in workers:
                worker.join(timeout=5)
