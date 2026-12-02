"""Journal de l'assistant : questions non comprises, recherches sans résultat et réponses jugées inutiles."""
from collections import Counter
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from apps.ia.langage import normaliser
from apps.ia.models import MessageIA


class Command(BaseCommand):
    help = "Affiche les questions que l'assistant n'a pas comprises ou qui ont reçu un avis négatif."

    def add_arguments(self, parser):
        parser.add_argument("--jours", type=int, default=30, help="Période analysée (30 jours par défaut).")
        parser.add_argument("--limite", type=int, default=40, help="Nombre de lignes détaillées.")

    def handle(self, *args, **options):
        depuis = timezone.now() - timedelta(days=options["jours"])
        reponses = MessageIA.objects.filter(role=MessageIA.ROLE_IA, cree_le__gte=depuis)
        total = reponses.count()
        non_compris = reponses.filter(issue=MessageIA.ISSUE_NON_COMPRIS).count()
        sans_resultat = reponses.filter(issue=MessageIA.ISSUE_SANS_RESULTAT).count()
        utiles = reponses.filter(avis=1).count()
        inutiles = reponses.filter(avis=-1).count()

        self.stdout.write(f"Période : {options['jours']} derniers jours")
        self.stdout.write(f"Réponses de l'assistant : {total}")
        self.stdout.write(f"  non comprises : {non_compris} | recherches sans résultat : {sans_resultat}")
        self.stdout.write(f"  avis utile : {utiles} | avis pas utile : {inutiles}")

        problemes = (
            reponses.filter(Q(issue__in=[MessageIA.ISSUE_NON_COMPRIS, MessageIA.ISSUE_SANS_RESULTAT]) | Q(avis=-1))
            .select_related("conversation")
            .order_by("-id")
        )
        lignes = []
        for message in problemes[:500]:
            question = (
                message.conversation.messages.filter(role=MessageIA.ROLE_USER, id__lt=message.id).order_by("-id").first()
            )
            if message.avis == -1:
                etiquette = "pas utile"
            elif message.issue == MessageIA.ISSUE_NON_COMPRIS:
                etiquette = "non compris"
            else:
                etiquette = "sans résultat"
            lignes.append((message, etiquette, question.contenu if question else "?"))

        if not lignes:
            self.stdout.write("\nAucun problème enregistré sur la période.")
            return

        self.stdout.write("\nQuestions les plus fréquentes parmi les problèmes :")
        compteur = Counter(normaliser(q).strip() for _, _, q in lignes)
        for question, nombre in compteur.most_common(10):
            self.stdout.write(f"  {nombre} x  {question}")

        self.stdout.write(f"\nDétail ({min(len(lignes), options['limite'])} plus récents) :")
        for message, etiquette, question in lignes[: options["limite"]]:
            self.stdout.write(f"  [{message.cree_le:%d/%m %H:%M}] {etiquette} : {question}")