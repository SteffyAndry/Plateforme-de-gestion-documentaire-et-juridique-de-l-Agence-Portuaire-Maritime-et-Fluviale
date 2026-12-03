import uuid

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.ged import fichiers
from apps.ged.models import FichierPurgeEnAttente, Version


class Command(BaseCommand):
    help = "Nettoie les fichiers de la file de purge definitive."

    def add_arguments(self, parser):
        parser.add_argument(
            "--limite",
            type=int,
            default=100,
            help="Nombre maximal de fichiers traites.",
        )
        parser.add_argument(
            "--document-public-id",
            default=None,
            help="Ne traite que les entrees associees a cet identifiant public.",
        )

    def handle(self, *args, **options):
        limite = options["limite"]

        if limite < 1 or limite > 1000:
            raise CommandError(
                "La limite doit etre comprise entre 1 et 1000."
            )

        document_public_id = options["document_public_id"]
        requete = FichierPurgeEnAttente.objects.all()

        if document_public_id is not None:
            try:
                document_public_id = uuid.UUID(str(document_public_id))
            except (ValueError, TypeError, AttributeError) as erreur:
                raise CommandError(
                    "L'identifiant public doit etre un UUID valide."
                ) from erreur

            requete = requete.filter(
                document_public_id=document_public_id
            )

        identifiants = list(
            requete
            .order_by("cree_le", "id")
            .values_list("pk", flat=True)[:limite]
        )

        nettoyes = 0
        echecs = 0

        for identifiant in identifiants:
            with transaction.atomic():
                entree = (
                    FichierPurgeEnAttente.objects
                    .select_for_update()
                    .filter(pk=identifiant)
                    .first()
                )

                if entree is None:
                    continue

                try:
                    if Version.objects.filter(
                        fichier_chemin=entree.chemin
                    ).exists():
                        raise ValueError(
                            "Une version GED reference encore ce fichier."
                        )

                    fichiers.supprimer_apres_purge(
                        entree.chemin,
                        entree.sha256,
                    )

                    entree.delete()
                    nettoyes += 1

                except Exception as erreur:
                    entree.tentatives += 1
                    entree.dernier_essai = timezone.now()
                    entree.derniere_erreur = (
                        f"{type(erreur).__name__}: {erreur}"
                    )[:2000]

                    entree.save(
                        update_fields=[
                            "tentatives",
                            "dernier_essai",
                            "derniere_erreur",
                        ]
                    )

                    echecs += 1

        restant = FichierPurgeEnAttente.objects.count()

        self.stdout.write(
            self.style.SUCCESS(
                f"Nettoyage termine : {nettoyes} fichier(s) traite(s), "
                f"{echecs} echec(s), {restant} restant(s)."
            )
        )