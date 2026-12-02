"""Crée (ou supprime) des documents de démonstration pour tester l'assistant IA.

    python manage.py creer_donnees_demo_ia --dry-run    (teste tout puis annule)
    python manage.py creer_donnees_demo_ia              (crée les documents)
    python manage.py creer_donnees_demo_ia --supprimer  (retire les documents de démonstration)

Tous les documents créés ont une référence qui commence par « DEMO-IA- ».
Les référentiels (types, statuts, autorités...) sont lus dans la base : aucun code n'est supposé.
"""
from datetime import date

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts import roles
from apps.accounts.models import Service
from apps.ged.models import Document
from apps.ia.langage import normaliser
from apps.juridique.models import RelationJuridique, TexteJuridique
from apps.publication.models import Publication
from apps.referentiels.models import (
    Autorite,
    Categorie,
    Domaine,
    Langue,
    NiveauConfidentialite,
    StatutJuridique,
    TypeDocument,
    TypeRelation,
    TypeTexte,
)
from apps.workflow.models import WorkflowInstance

PREFIXE = "DEMO-IA-"

# (année, numéro, mot-clé du type de texte, titre officiel, objet, étape du circuit, publié)
TEXTES = [
    (2012, "2012-005", "loi", "Loi portant code des ports maritimes et fluviaux", "Fixe le cadre général de l'exploitation des ports.", "PUBLIE", True),
    (2015, "2015-118", "decret", "Décret relatif à l'organisation de la police portuaire", "Définit les missions et les pouvoirs de la police portuaire.", "PUBLIE", True),
    (2017, "2017-342", "decret", "Décret fixant les redevances portuaires", "Détermine les redevances dues par les navires et les marchandises.", "PUBLIE", True),
    (2018, "2018-076", "arrete", "Arrêté relatif à la sécurité des quais", "Prescrit les règles de sécurité applicables sur les quais.", "VALIDATION", False),
    (2019, "2019-210", "decret", "Décret portant création du Comité de coordination portuaire", "Crée un comité chargé de coordonner les acteurs du port.", "PUBLIE", True),
    (2020, "2020-012", "arrete", "Arrêté fixant les horaires d'accès au port", "Fixe les horaires d'ouverture et d'accès aux installations.", "VERIFICATION", False),
    (2021, "2021-154", "decret", "Décret modifiant le décret fixant les redevances portuaires", "Révise le barème des redevances portuaires.", "PUBLIE", True),
    (2022, "2022-033", "arrete", "Arrêté relatif à la gestion des déchets de navires", "Organise la collecte des déchets des navires.", "PREPARATION", False),
    (2023, "2023-089", "ordonnance", "Ordonnance portant régime du pilotage", "Définit le régime du pilotage dans les ports.", "VALIDATION", False),
    (2024, "2024-021", "decret", "Décret relatif au transport fluvial de marchandises", "Encadre le transport fluvial de marchandises.", "BROUILLON", False),
    (2025, "2025-007", "arrete", "Arrêté relatif à l'accueil des navires de croisière", "Définit les conditions d'accueil des navires de croisière.", "PUBLIE", True),
    (2025, "2025-019", "circulaire", "Circulaire d'application de l'arrêté sur la sécurité des quais", "Précise les modalités d'application de l'arrêté de 2018.", "PREPARATION", False),
]

# (source, cible, mot-clé du type de relation, validée)
RELATIONS = [
    ("2021-154", "2017-342", "modifi", True),
    ("2015-118", "2012-005", "complet", True),
    ("2019-210", "2012-005", "applique", False),
    ("2025-019", "2018-076", "applique", False),
]

NON_JURIDIQUES = [
    ("Rapport annuel d'activité 2025", "PUBLIE", True),
    ("Note de service relative aux congés", "PREPARATION", False),
    ("Procès-verbal du comité de direction de novembre", "VALIDATION", False),
]


class Command(BaseCommand):
    help = "Crée ou supprime des documents de démonstration pour tester l'assistant IA."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Teste la création, puis annule tout.")
        parser.add_argument("--supprimer", action="store_true", help="Supprime les documents de démonstration.")
        parser.add_argument("--force", action="store_true", help="Autorise l'exécution hors mode DEBUG.")

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError("Commande réservée au développement (DEBUG désactivé). Ajoutez --force si vous êtes sûr.")
        if options["supprimer"]:
            self._supprimer()
            return
        if Document.objects.filter(reference__startswith=PREFIXE).exists():
            raise CommandError("Des documents de démonstration existent déjà. Lancez d'abord --supprimer.")
        with transaction.atomic():
            bilan = self._creer()
            if options["dry_run"]:
                transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS(bilan))
        if options["dry_run"]:
            self.stdout.write("Simulation terminée : tout a été annulé. Relancez sans --dry-run pour créer les données.")

    # ------------------------------------------------------------------ #

    def _supprimer(self):
        documents = Document.objects.filter(reference__startswith=PREFIXE)
        ids = list(documents.values_list("pk", flat=True))
        if not ids:
            self.stdout.write("Aucun document de démonstration à supprimer.")
            return
        try:
            with transaction.atomic():
                Publication.objects.filter(document_id__in=ids).delete()
                RelationJuridique.objects.filter(
                    Q(texte_source__document_id__in=ids) | Q(texte_cible__document_id__in=ids)
                ).delete()
                WorkflowInstance.objects.filter(document_id__in=ids).delete()
                TexteJuridique.objects.filter(document_id__in=ids).delete()
                documents.delete()
        except Exception as erreur:
            raise CommandError(
                "Suppression refusée par la base (protections du projet) : "
                f"{erreur}\nSupprimez ces documents depuis l'application (référence DEMO-IA-...)."
            )
        self.stdout.write(self.style.SUCCESS(f"{len(ids)} document(s) de démonstration supprimé(s)."))

    def _creer(self):
        User = get_user_model()

        def utilisateur(role):
            return User.objects.filter(groups__name=role, is_active=True).order_by("pk").first()

        agent_jur = utilisateur(roles.AGENT_JURIDIQUE)
        responsable = utilisateur(roles.RESPONSABLE_JURIDIQUE)
        agent_apmf = utilisateur(roles.AGENT_APMF)
        auteur = agent_jur or responsable
        if auteur is None:
            raise CommandError("Aucun compte avec le rôle agent juridique ou responsable juridique.")
        validateur = responsable or auteur
        proprietaire_ged = agent_apmf or auteur
        service_jur = getattr(auteur, "service", None) or Service.objects.order_by("pk").first()
        service_ged = getattr(proprietaire_ged, "service", None) or service_jur
        if service_jur is None:
            raise CommandError("Aucun service n'existe dans la base.")

        types_texte = list(TypeTexte.objects.filter(actif=True))
        statuts = list(StatutJuridique.objects.filter(actif=True))
        autorites = list(Autorite.objects.filter(actif=True))
        domaines = list(Domaine.objects.filter(actif=True))
        categories = list(Categorie.objects.filter(actif=True))
        types_relation = list(TypeRelation.objects.filter(actif=True, est_principal=True))
        types_document = list(TypeDocument.objects.filter(actif=True))
        if not types_texte or not statuts or not types_relation or not types_document:
            raise CommandError("Référentiels incomplets (types de texte, statuts, relations ou types de document).")
        langue = Langue.objects.filter(code="fr").first() or Langue.objects.filter(actif=True).first()
        niveau_public = NiveauConfidentialite.objects.filter(rang=1).first() or NiveauConfidentialite.objects.order_by("rang").first()
        niveau_interne = NiveauConfidentialite.objects.filter(rang=2).first() or niveau_public

        def choisir(liste, mot, position):
            mot = normaliser(mot)
            for element in liste:
                if mot in normaliser(f"{element.code} {element.libelle}"):
                    return element
            return liste[position % len(liste)]

        type_doc_texte = choisir(types_document, "texte", 0)
        type_doc_autre = choisir(types_document, "autre", 0)
        applicables = [s for s in statuts if s.est_applicable]
        publiables = [s for s in applicables if s.autorise_publication] or applicables or statuts
        non_applicables = [s for s in statuts if not s.est_applicable and s.code != "non_verifie"] or statuts

        maintenant = timezone.now()
        textes_par_numero = {}
        for i, (annee, numero, mot_type, titre, objet, etape, publie) in enumerate(TEXTES):
            if publie:
                statut = publiables[i % len(publiables)]
            elif etape == "VALIDATION":
                statut = (applicables or statuts)[i % len(applicables or statuts)]
            else:
                statut = non_applicables[i % len(non_applicables)]
            document = Document.objects.create(
                titre=titre,
                type_document=type_doc_texte,
                categorie=categories[i % len(categories)] if categories else None,
                service=service_jur,
                proprietaire=auteur,
                auteur="Démonstration IA",
                niveau_confidentialite=niveau_public if publie else niveau_interne,
                langue=langue,
                source="Démonstration IA",
                reference=f"{PREFIXE}{numero}",
                date_document=date(annee, 3, 15),
                est_juridique=True,
            )
            texte = TexteJuridique.objects.create(
                document=document,
                type_texte=choisir(types_texte, mot_type, i),
                numero=numero,
                annee=annee,
                titre_officiel=titre,
                objet=objet,
                date_texte=date(annee, 3, 15),
                date_publication=date(annee, 4, 1),
                date_entree_vigueur=date(annee, 5, 1) if statut.est_applicable else None,
                autorite=autorites[i % len(autorites)] if autorites else None,
                domaine=domaines[i % len(domaines)] if domaines else None,
                langue=langue,
                source="Démonstration IA",
                reference_publication=f"JO n° {numero}",
                statut=statut,
                cree_par=auteur,
            )
            textes_par_numero[numero] = texte
            WorkflowInstance.objects.create(
                document=document, definition=WorkflowInstance.Definition.JURIDIQUE, etat=etape, cree_par=auteur
            )
            if publie:
                Publication.objects.create(
                    document=document, etat=Publication.Etat.PUBLIE, publie_par=validateur, date_publication=maintenant
                )

        for source, cible, mot, validee in RELATIONS:
            RelationJuridique.objects.create(
                texte_source=textes_par_numero[source],
                texte_cible=textes_par_numero[cible],
                type_relation=choisir(types_relation, mot, 0),
                date_effet=date(2021, 6, 1),
                precision="Relation de démonstration.",
                cree_par=auteur,
                valide_par=validateur if validee else None,
                date_validation=maintenant if validee else None,
            )

        for j, (titre, etape, publie) in enumerate(NON_JURIDIQUES):
            document = Document.objects.create(
                titre=titre,
                type_document=type_doc_autre,
                categorie=categories[j % len(categories)] if categories else None,
                service=service_ged,
                proprietaire=proprietaire_ged,
                auteur="Démonstration IA",
                niveau_confidentialite=niveau_public if publie else niveau_interne,
                langue=langue,
                source="Démonstration IA",
                reference=f"{PREFIXE}DOC-{j + 1:02d}",
                est_juridique=False,
            )
            WorkflowInstance.objects.create(
                document=document, definition=WorkflowInstance.Definition.GED_STANDARD, etat=etape, cree_par=proprietaire_ged
            )
            if publie:
                Publication.objects.create(
                    document=document, etat=Publication.Etat.PUBLIE, publie_par=validateur, date_publication=maintenant
                )

        return (
            f"{len(TEXTES)} textes juridiques, {len(RELATIONS)} relations et {len(NON_JURIDIQUES)} documents non juridiques "
            "créés (références DEMO-IA-...)."
        )