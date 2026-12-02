"""Charge des documents fictifs pour la démonstration du portail (environnement de développement).

Chaque document passe par le service de dépôt habituel (fichier stocké, empreinte SHA-256, audit),
puis sa version est validée et publiée par le responsable juridique. Les documents sont marqués
par le mot-clé « démonstration » et leur source indique qu'ils sont fictifs.

Lancement : python manage.py charger_demo
"""

import textwrap
from datetime import date

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Service
from apps.audit.models import AuditLog
from apps.audit.services import journaliser
from apps.ged import fichiers, services
from apps.ged.models import Document, MotCle, Version
from apps.indexation import traitement
from apps.juridique.models import RelationJuridique, StatutHistorique, TexteJuridique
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

MOT_DEMO = "démonstration"
SOURCE = "Données de démonstration (texte fictif sans valeur juridique)"

DEMO = [
    {
        "cle": "loi-2024-007",
        "juridique": True,
        "type_document": "texte_juridique",
        "type_texte": "loi",
        "numero": "2024-007",
        "annee": 2024,
        "titre": "Loi n° 2024-007 portant organisation générale des activités portuaires maritimes et fluviales",
        "objet": "Fixe le cadre général de l'exploitation, de la sûreté et de la tarification des ports maritimes et fluviaux et définit les missions de l'Agence Portuaire Maritime et Fluviale.",
        "date": date(2024, 3, 12),
        "publication": date(2024, 3, 20),
        "vigueur": date(2024, 4, 1),
        "autorite": "assemblee_nationale",
        "domaine": "exploitation_portuaire",
        "categorie": "juridique-lois",
        "reference": "Loi n° 2024-007",
        "ref_publication": "JO (démonstration) du 20 mars 2024",
        "histoire": [("en_vigueur", date(2024, 4, 1), None)],
        "articles": [
            "Les ports maritimes et fluviaux de Madagascar sont organisés et exploités selon les principes de continuité, d'égalité d'accès et de sécurité.",
            "L'Agence Portuaire Maritime et Fluviale assure la gestion, la police et la promotion des activités portuaires.",
            "Un décret fixe les redevances portuaires et les conditions de leur perception.",
        ],
    },
    {
        "cle": "decret-2023-415",
        "juridique": True,
        "type_document": "texte_juridique",
        "type_texte": "decret",
        "numero": "2023-415",
        "annee": 2023,
        "titre": "Décret n° 2023-415 relatif à la sûreté des installations portuaires",
        "objet": "Définit les mesures de sûreté applicables aux installations portuaires ouvertes au trafic international.",
        "date": date(2023, 8, 10),
        "publication": date(2023, 8, 18),
        "vigueur": date(2023, 9, 1),
        "autorite": "primature",
        "domaine": "surete_portuaire",
        "categorie": "juridique-decrets",
        "reference": "Décret n° 2023-415",
        "ref_publication": "JO (démonstration) du 18 août 2023",
        "histoire": [
            ("en_vigueur", date(2023, 9, 1), date(2025, 5, 31)),
            ("abroge", date(2025, 6, 1), None),
        ],
        "articles": [
            "Chaque installation portuaire dispose d'un plan de sûreté approuvé par l'autorité compétente.",
            "L'accès aux zones sensibles est limité aux personnes habilitées.",
        ],
    },
    {
        "cle": "decret-2025-132",
        "juridique": True,
        "type_document": "texte_juridique",
        "type_texte": "decret",
        "numero": "2025-132",
        "annee": 2025,
        "titre": "Décret n° 2025-132 fixant les redevances portuaires et leurs modalités de perception",
        "objet": "Établit le barème des redevances de navigation, de stationnement et de manutention perçues dans les ports de Madagascar.",
        "date": date(2025, 2, 18),
        "publication": date(2025, 2, 26),
        "vigueur": date(2025, 3, 1),
        "autorite": "primature",
        "domaine": "redevances_tarifs",
        "categorie": "juridique-decrets",
        "reference": "Décret n° 2025-132",
        "ref_publication": "JO (démonstration) du 26 février 2025",
        "histoire": [
            ("en_vigueur", date(2025, 3, 1), date(2025, 8, 31)),
            ("modifie", date(2025, 9, 1), None),
        ],
        "articles": [
            "Les redevances portuaires sont perçues par l'Agence Portuaire Maritime et Fluviale selon le barème annexé.",
            "Les redevances de stationnement sont calculées par période de vingt-quatre heures.",
            "Le barème peut être modifié par arrêté du ministre chargé des transports.",
        ],
    },
    {
        "cle": "arrete-2025-041",
        "juridique": True,
        "type_document": "texte_juridique",
        "type_texte": "arrete",
        "numero": "2025-041",
        "annee": 2025,
        "titre": "Arrêté n° 2025-041 modifiant le barème des redevances de stationnement",
        "objet": "Actualise les tarifs de stationnement des navires à quai et des conteneurs sur les terminaux.",
        "date": date(2025, 8, 14),
        "publication": date(2025, 8, 22),
        "vigueur": date(2025, 9, 1),
        "autorite": "ministere_transports",
        "domaine": "redevances_tarifs",
        "categorie": "juridique-arretes",
        "reference": "Arrêté n° 2025-041",
        "ref_publication": "JO (démonstration) du 22 août 2025",
        "histoire": [("en_vigueur", date(2025, 9, 1), None)],
        "articles": [
            "Les tarifs de stationnement prévus au décret n° 2025-132 sont remplacés par ceux de l'annexe.",
            "Le présent arrêté entre en vigueur le 1er septembre 2025.",
        ],
    },
    {
        "cle": "decret-2025-210",
        "juridique": True,
        "type_document": "texte_juridique",
        "type_texte": "decret",
        "numero": "2025-210",
        "annee": 2025,
        "titre": "Décret n° 2025-210 relatif à la sûreté des installations portuaires",
        "objet": "Remplace le dispositif de 2023 et renforce les obligations de contrôle d'accès et de plan de sûreté.",
        "date": date(2025, 5, 12),
        "publication": date(2025, 5, 20),
        "vigueur": date(2025, 6, 1),
        "autorite": "primature",
        "domaine": "surete_portuaire",
        "categorie": "juridique-decrets",
        "reference": "Décret n° 2025-210",
        "ref_publication": "JO (démonstration) du 20 mai 2025",
        "histoire": [("en_vigueur", date(2025, 6, 1), None)],
        "articles": [
            "Chaque installation portuaire établit un plan de sûreté révisé tous les deux ans.",
            "Le décret n° 2023-415 est abrogé.",
            "Un comité de sûreté portuaire suit l'application du plan dans chaque port.",
        ],
    },
    {
        "cle": "arrete-2026-018",
        "juridique": True,
        "type_document": "texte_juridique",
        "type_texte": "arrete",
        "numero": "2026-018",
        "annee": 2026,
        "titre": "Arrêté n° 2026-018 portant règlement du pilotage dans les ports maritimes",
        "objet": "Fixe les conditions d'exercice du pilotage, les zones obligatoires et les tarifs associés.",
        "date": date(2026, 2, 3),
        "publication": date(2026, 2, 10),
        "vigueur": date(2026, 3, 1),
        "autorite": "ministere_transports",
        "domaine": "navigation_pilotage",
        "categorie": "juridique-arretes",
        "reference": "Arrêté n° 2026-018",
        "ref_publication": "JO (démonstration) du 10 février 2026",
        "histoire": [("en_vigueur", date(2026, 3, 1), None)],
        "articles": [
            "Le pilotage est obligatoire pour les navires dépassant le tonnage fixé en annexe.",
            "Les pilotes sont agréés par l'Agence Portuaire Maritime et Fluviale.",
        ],
    },
    {
        "cle": "circulaire-2026-003",
        "juridique": True,
        "type_document": "texte_juridique",
        "type_texte": "circulaire",
        "numero": "2026-003",
        "annee": 2026,
        "titre": "Circulaire n° 2026-003 relative aux procédures de passation des marchés de l'Agence",
        "objet": "Précise les seuils, les délais et les pièces exigées pour les marchés passés par l'APMF.",
        "date": date(2026, 4, 7),
        "publication": date(2026, 4, 9),
        "vigueur": date(2026, 4, 15),
        "autorite": "apmf_direction_generale",
        "domaine": "marches_publics",
        "categorie": "juridique-circulaires",
        "reference": "Circulaire n° 2026-003",
        "ref_publication": "Recueil interne (démonstration) 2026",
        "histoire": [("en_vigueur", date(2026, 4, 15), None)],
        "articles": [
            "Les marchés d'un montant supérieur au seuil sont soumis à appel d'offres.",
            "Les services transmettent leur dossier au moins trente jours avant la date de lancement.",
        ],
    },
    {
        "cle": "convention-2025-c07",
        "juridique": True,
        "type_document": "texte_juridique",
        "type_texte": "convention",
        "numero": "2025-C07",
        "annee": 2025,
        "titre": "Convention de gestion du terminal à conteneurs du port de Toamasina",
        "objet": "Définit les droits et obligations de l'APMF et de l'exploitant du terminal, ainsi que le régime des redevances associées.",
        "date": date(2025, 11, 5),
        "publication": date(2025, 11, 12),
        "vigueur": date(2026, 1, 1),
        "autorite": "apmf_direction_generale",
        "domaine": "exploitation_portuaire",
        "categorie": "juridique-conventions",
        "reference": "Convention n° 2025-C07",
        "ref_publication": "Recueil interne (démonstration) 2025",
        "histoire": [("partiellement_en_vigueur", date(2026, 1, 1), None)],
        "articles": [
            "L'exploitant assure la manutention des conteneurs au terminal de Toamasina.",
            "Les redevances dues à l'Agence sont fixées conformément à la réglementation en vigueur.",
        ],
    },
    {
        "cle": "decision-2026-d12",
        "juridique": True,
        "type_document": "texte_juridique",
        "type_texte": "decision",
        "numero": "2026-D12",
        "annee": 2026,
        "titre": "Décision n° 2026-D12 portant création du comité de sûreté portuaire",
        "objet": "Institue un comité chargé de suivre l'application du plan de sûreté dans chaque port.",
        "date": date(2026, 6, 18),
        "publication": date(2026, 6, 20),
        "vigueur": date(2026, 7, 1),
        "autorite": "apmf_direction_generale",
        "domaine": "surete_portuaire",
        "categorie": "juridique-decisions",
        "reference": "Décision n° 2026-D12",
        "ref_publication": "Recueil interne (démonstration) 2026",
        "histoire": [("en_vigueur", date(2026, 7, 1), None)],
        "articles": [
            "Il est créé, dans chaque port, un comité de sûreté portuaire.",
            "Le comité se réunit au moins une fois par trimestre et rend compte au Directeur général.",
        ],
    },
    {
        "cle": "rapport-activite-2025",
        "juridique": False,
        "type_document": "rapport",
        "titre": "Rapport d'activité 2025 de l'Agence Portuaire Maritime et Fluviale",
        "objet": "Bilan de l'activité portuaire, des investissements et des résultats de l'exercice 2025.",
        "date": date(2026, 3, 30),
        "categorie": "institutionnel-rapports-dactivite",
        "reference": "APMF/DG/2026/RA-2025",
        "articles": [
            "Le trafic de conteneurs a progressé dans les principaux ports de l'île.",
            "Les investissements ont porté sur les quais, le dragage et la sûreté.",
        ],
    },
    {
        "cle": "guide-escale",
        "juridique": False,
        "type_document": "procedure",
        "titre": "Guide de l'usager : formalités d'escale et de départ des navires",
        "objet": "Décrit pas à pas les formalités administratives à accomplir lors de l'escale d'un navire.",
        "date": date(2026, 1, 20),
        "categorie": "administratif-procedures",
        "reference": "APMF/DEX/2026/GU-01",
        "articles": [
            "Le capitaine ou l'agent maritime transmet la déclaration d'arrivée avant l'entrée au port.",
            "Les redevances sont réglées avant la délivrance de l'autorisation de départ.",
        ],
    },
]

# (source, type de relation dans le sens principal, cible, date d'effet)
RELATIONS = [
    ("decret-2025-132", "applique", "loi-2024-007", None),
    ("arrete-2025-041", "modifie", "decret-2025-132", date(2025, 9, 1)),
    ("decret-2025-210", "abroge", "decret-2023-415", date(2025, 6, 1)),
    ("decret-2025-210", "applique", "loi-2024-007", None),
    ("arrete-2026-018", "applique", "loi-2024-007", None),
    ("circulaire-2026-003", "renvoie_a", "loi-2024-007", None),
    ("convention-2025-c07", "renvoie_a", "loi-2024-007", None),
    ("decision-2026-d12", "applique", "decret-2025-210", None),
]


def _lignes(item):
    lignes = ["DOCUMENT DE DÉMONSTRATION — TEXTE FICTIF SANS VALEUR JURIDIQUE", ""]
    lignes += textwrap.wrap(item["titre"], 80) + [""]
    lignes += textwrap.wrap(item["objet"], 90) + [""]
    for numero, article in enumerate(item["articles"], 1):
        lignes += textwrap.wrap(f"{numero}. {article}", 90) + [""]
    return lignes


def _pdf(lignes):
    """PDF d'une page avec du texte natif (extractible), encodé en WinAnsi pour les accents."""

    def echapper(texte):
        return texte.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    flux = "BT\n/F1 11 Tf\n60 790 Td\n15 TL\n"
    for ligne in lignes[:48]:
        flux += f"({echapper(ligne)}) '\n"
    flux += "ET"
    contenu = flux.encode("cp1252", errors="replace")
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(contenu) + contenu + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    sortie = bytearray(b"%PDF-1.4\n")
    positions = []
    for numero, objet in enumerate(objets, 1):
        positions.append(len(sortie))
        sortie += f"{numero} 0 obj\n".encode() + objet + b"\nendobj\n"
    xref = len(sortie)
    sortie += f"xref\n0 {len(objets) + 1}\n".encode() + b"0000000000 65535 f \n"
    for position in positions:
        sortie += f"{position:010d} 00000 n \n".encode()
    sortie += (
        f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(sortie)


class Command(BaseCommand):
    help = "Charge des documents fictifs (publiés, validés, reliés) pour la démonstration du portail."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Autorise l'exécution hors DEBUG.")
        parser.add_argument(
            "--sans-indexation", action="store_true", help="Ne lance pas l'indexation du contenu."
        )

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError(
                "Commande réservée au développement (DEBUG est désactivé). "
                "Ajoute --force seulement si tu es certain de vouloir l'exécuter ici."
            )
        Utilisateur = get_user_model()
        try:
            ctx = {
                "agent_jur": Utilisateur.objects.get(username="agent_jur"),
                "agent_apmf": Utilisateur.objects.get(username="agent_apmf"),
                "resp": Utilisateur.objects.get(username="resp_jur"),
                "service": Service.objects.filter(code="SJ").first() or Service.objects.first(),
                "langue": Langue.objects.get(code="fr"),
                "public": NiveauConfidentialite.objects.get(code="public"),
            }
        except (Utilisateur.DoesNotExist, Langue.DoesNotExist, NiveauConfidentialite.DoesNotExist) as erreur:
            raise CommandError(f"Données de développement introuvables : {erreur}") from erreur
        if ctx["service"] is None:
            raise CommandError("Aucun service n'existe : crée d'abord un service.")

        mot, _ = MotCle.objects.get_or_create(libelle=MOT_DEMO)
        textes = {}
        crees = 0
        for item in DEMO:
            existant = Document.objects.filter(titre=item["titre"], mots_cles=mot).first()
            if existant:
                textes[item["cle"]] = TexteJuridique.objects.filter(document=existant).first()
                self.stdout.write(f"Déjà présent : {item['titre']}")
                continue
            if self._creer(item, ctx, mot, textes):
                crees += 1
                self.stdout.write(self.style.SUCCESS(f"Créé et publié : {item['titre']}"))

        relations = self._relier(ctx, textes)

        if not options["sans_indexation"]:
            traites = traitement.traiter_en_attente(100)
            self.stdout.write(f"Indexation du contenu : {traites} tâche(s) traitée(s).")

        self.stdout.write(
            self.style.SUCCESS(f"Terminé : {crees} document(s) créé(s), {relations} relation(s) créée(s).")
        )

    def _creer(self, item, ctx, mot, textes):
        auteur = ctx["agent_jur"] if item["juridique"] else ctx["agent_apmf"]
        service = getattr(auteur, "service", None) or ctx["service"]
        version = None
        try:
            with transaction.atomic():
                champs = {
                    "titre": item["titre"],
                    "type_document": TypeDocument.objects.get(code=item["type_document"]),
                    "service": service,
                    "niveau_confidentialite": ctx["public"],
                    "est_juridique": item["juridique"],
                    "categorie": Categorie.objects.get(code=item["categorie"]),
                    "langue": ctx["langue"],
                    "description": item["objet"],
                    "reference": item["reference"],
                    "source": SOURCE,
                    "date_document": item["date"],
                }
                fichier = SimpleUploadedFile(
                    f"{item['cle']}.pdf", _pdf(_lignes(item)), content_type="application/pdf"
                )
                version = services.deposer_document(
                    auteur=auteur,
                    fichier=fichier,
                    champs=champs,
                    motif="Chargement de démonstration",
                )
                document = version.document
                document.mots_cles.add(mot)

                Version.objects.filter(pk=version.pk).update(
                    statut="VALIDEE", date_validation=timezone.now(), validateur=ctx["resp"]
                )
                texte = self._fiche(item, document, version, ctx) if item["juridique"] else None
                Publication.objects.create(document=document, version=version, publie_par=ctx["resp"])
                journaliser(
                    AuditLog.Action.VALIDATION,
                    utilisateur=ctx["resp"],
                    objet=document,
                    request=None,
                    nouvelle_valeur={"version": version.numero, "demonstration": True},
                )
                journaliser(
                    AuditLog.Action.PUBLICATION,
                    utilisateur=ctx["resp"],
                    objet=document,
                    request=None,
                    nouvelle_valeur={"version": version.numero, "demonstration": True},
                )
        except Exception as erreur:  # noqa: BLE001 - on affiche la cause et on continue
            if version is not None:
                fichiers.supprimer(version.fichier_chemin)
            self.stdout.write(
                self.style.WARNING(
                    f"IGNORÉ : {item['titre']}\n    {type(erreur).__name__} : {str(erreur)[:400]}"
                )
            )
            return False
        textes[item["cle"]] = texte
        return True

    def _fiche(self, item, document, version, ctx):
        texte = TexteJuridique.objects.create(
            document=document,
            type_texte=TypeTexte.objects.get(code=item["type_texte"]),
            numero=item["numero"],
            annee=item["annee"],
            titre_officiel=item["titre"],
            objet=item["objet"],
            date_texte=item["date"],
            date_publication=item["publication"],
            date_entree_vigueur=item["vigueur"],
            autorite=Autorite.objects.get(code=item["autorite"]),
            domaine=Domaine.objects.get(code=item["domaine"]),
            langue=ctx["langue"],
            source=SOURCE,
            reference_publication=item["ref_publication"],
            statut=StatutJuridique.objects.get(code=item["histoire"][-1][0]),
            version_originale=version,
            date_derniere_verification=timezone.localdate(),
            verifie_par=ctx["resp"],
            cree_par=ctx["agent_jur"],
        )
        for code, debut, fin in item["histoire"]:
            StatutHistorique.objects.create(
                texte=texte,
                statut=StatutJuridique.objects.get(code=code),
                date_effet_debut=debut,
                date_effet_fin=fin,
                propose_par=ctx["agent_jur"],
                valide_par=ctx["resp"],
                date_validation=timezone.now(),
            )
        return texte

    def _relier(self, ctx, textes):
        crees = 0
        for source, code, cible, date_effet in RELATIONS:
            t_source, t_cible = textes.get(source), textes.get(cible)
            if t_source is None or t_cible is None:
                self.stdout.write(f"Relation ignorée (texte absent) : {source} → {cible}")
                continue
            type_relation = TypeRelation.objects.get(code=code)
            if RelationJuridique.objects.filter(
                texte_source=t_source, texte_cible=t_cible, type_relation=type_relation
            ).exists():
                continue
            try:
                with transaction.atomic():
                    RelationJuridique.objects.create(
                        texte_source=t_source,
                        texte_cible=t_cible,
                        type_relation=type_relation,
                        date_effet=date_effet,
                        cree_par=ctx["agent_jur"],
                        valide_par=ctx["resp"],
                        date_validation=timezone.now(),
                    )
                crees += 1
            except Exception as erreur:  # noqa: BLE001
                self.stdout.write(
                    self.style.WARNING(f"Relation ignorée : {source} → {cible} ({str(erreur)[:200]})")
                )
        return crees
