"""Charge un volume représentatif de données fictives pour les tests de charge (CDC §34, §35).

Sécurité : refuse de tourner hors d'une base dont le nom commence par « jdoc_charge ».

Contenu : documents GED et textes juridiques (dont 75 % publiés avec statut, historique de statut,
version validée et publication), versions, texte indexé (le plein texte est alimenté par les
déclencheurs PostgreSQL habituels), mots-clés, relations juridiques et comptes utilisateurs.
Les chemins de fichiers sont fictifs : les téléchargements réels se mesurent séparément.

Lancement : python manage.py charger_charge --documents 20000
"""

import hashlib
import random
import time
from datetime import date, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts import roles
from apps.accounts.models import Service
from apps.accounts.policy import documents_publics
from apps.ged.models import Document, MotCle, Version
from apps.indexation.models import ContenuIndexe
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

Utilisateur = get_user_model()
MOT_DE_PASSE = "Charge-test-123456"
SOURCE = "Données de charge (texte fictif sans valeur juridique)"

THEMES = [
    "redevance", "sûreté", "pilotage", "quai", "environnement", "stationnement", "manutention",
    "amarrage", "marché public", "ressources humaines", "cabotage", "chenal", "passagers",
    "marchandises", "douane", "remorquage", "balisage", "dragage", "avitaillement", "plan d'urgence",
]
POIDS = [30, 18, 16, 14, 12, 10, 9, 8, 7, 6, 5, 4, 4, 3, 3, 2, 2, 1, 1, 1]
GABARITS = [
    "Les opérations de {a} sont soumises aux dispositions de l'article {n} relatif à {b}.",
    "L'Agence Portuaire Maritime et Fluviale veille à la {a} et à la {b} dans les ports de Madagascar.",
    "Le barème applicable à la {a} peut être modifié par arrêté, après avis sur la {c}.",
    "Toute personne exerçant une activité de {a} doit respecter les règles de {b} et de {c}.",
    "L'article {n} précise les conditions de {a} ainsi que les obligations liées à la {b}.",
    "Un décret fixe les modalités de {a}, de {b} et de {c} dans les ports maritimes et fluviaux.",
]
TYPES_RELATION_PRINCIPAUX = None


def _texte(rng, jeton):
    phrases = []
    for _ in range(rng.randint(8, 24)):
        a, b, c = rng.choices(THEMES, weights=POIDS, k=3)
        phrases.append(rng.choice(GABARITS).format(a=a, b=b, c=c, n=rng.randint(1, 60)))
    phrases.append(f"Référence interne {jeton}.")
    return " ".join(phrases)


def _date_aleatoire(rng, min_jours=30, max_jours=3650):
    return date.today() - timedelta(days=rng.randint(min_jours, max_jours))


class Command(BaseCommand):
    help = "Charge des documents fictifs en volume (base jdoc_charge uniquement)."

    def add_arguments(self, parser):
        parser.add_argument("--documents", type=int, default=20000)
        parser.add_argument("--part-juridique", type=float, default=0.3)
        parser.add_argument("--utilisateurs", type=int, default=300)
        parser.add_argument("--relations", type=int, default=4000)
        parser.add_argument("--lot", type=int, default=500)
        parser.add_argument("--graine", type=int, default=2026)

    def handle(self, *args, **options):
        base = str(settings.DATABASES["default"]["NAME"])
        if not base.startswith("jdoc_charge"):
            raise CommandError(
                f"Refus : la base « {base} » n'est pas une base de charge (nom attendu : jdoc_charge…)."
            )
        debut = time.perf_counter()
        rng = random.Random(options["graine"])
        self.stdout.write(f"Base : {base}")

        ref = self._references()
        services = self._services()
        comptes = self._comptes(services)
        pool = self._utilisateurs(options["utilisateurs"], services)
        ref.update(comptes)
        ref["pool"] = pool
        ref["services"] = services
        ref["mots_cles"] = self._mots_cles()
        ref["part_juridique"] = options["part_juridique"]

        total = options["documents"]
        taille = max(1, options["lot"])
        deja = Document.objects.filter(titre__startswith="[charge]").count()
        self.stdout.write(f"Documents de charge déjà présents : {deja} ; à créer : {total}")
        for indice in range(0, total, taille):
            fin = min(indice + taille, total)
            with transaction.atomic():
                self._lot(deja + indice, deja + fin, ref, rng)
            self.stdout.write(
                f"  {fin}/{total} documents ({time.perf_counter() - debut:.0f} s)", ending="\r"
            )
        self.stdout.write("")

        self._relations(options["relations"], ref, rng)
        self._bilan(debut)

    # ------------------------------------------------------------------ références

    def _references(self):
        statut = {s.code: s for s in StatutJuridique.objects.all()}
        champ_statut = Version._meta.get_field("statut")
        valide = next(
            (v for v, _ in champ_statut.choices if str(v).upper().startswith("VALID")), "VALIDEE"
        )
        return {
            "type_juridique": TypeDocument.objects.get(code="texte_juridique"),
            "types_ged": list(TypeDocument.objects.filter(actif=True).exclude(code="texte_juridique")),
            "types_texte": list(TypeTexte.objects.filter(actif=True)),
            "autorites": list(Autorite.objects.filter(actif=True)),
            "domaines": list(Domaine.objects.filter(actif=True)),
            "categories": list(Categorie.objects.filter(actif=True)),
            "langues": {code: Langue.objects.filter(code=code).first() for code in ("fr", "mg", "en")},
            "niveaux": {n.code: n for n in NiveauConfidentialite.objects.all()},
            "statuts": statut,
            "statut_version_validee": valide,
        }

    def _services(self):
        services = list(Service.objects.filter(code__startswith="CH-", niveau="SERVICE"))
        if services:
            return services
        for d in range(1, 5):
            direction = Service.objects.create(
                code=f"CH-D{d}", libelle=f"Direction de charge {d}", niveau=Service.Niveau.DIRECTION
            )
            for s in range(1, 7):
                services.append(
                    Service.objects.create(
                        code=f"CH-D{d}-S{s}",
                        libelle=f"Service de charge {d}.{s}",
                        niveau="SERVICE",
                        parent=direction,
                    )
                )
        return services

    def _comptes(self, services):
        mot_de_passe = make_password(MOT_DE_PASSE)
        comptes = {}
        for nom, role in (
            ("charge_agent", roles.AGENT_APMF),
            ("charge_juridique", roles.AGENT_JURIDIQUE),
            ("charge_resp", roles.RESPONSABLE_JURIDIQUE),
            ("charge_admin", roles.ADMIN_APPLICATIF),
        ):
            utilisateur = Utilisateur.objects.filter(username=nom).first()
            if utilisateur is None:
                utilisateur = Utilisateur(
                    username=nom,
                    email=f"{nom}@charge.test",
                    password=mot_de_passe,
                    service=services[0],
                )
                if any(f.name == "matricule" for f in Utilisateur._meta.get_fields()):
                    utilisateur.matricule = nom.upper()
                utilisateur.save()
                roles.attribuer_role(utilisateur, role)
            comptes[nom] = utilisateur
        return {
            "agent": comptes["charge_agent"],
            "juridique": comptes["charge_juridique"],
            "resp": comptes["charge_resp"],
        }

    def _utilisateurs(self, nombre, services):
        existants = list(Utilisateur.objects.filter(username__startswith="charge_u"))
        if len(existants) >= nombre:
            return existants
        mot_de_passe = make_password(MOT_DE_PASSE)
        a_matricule = any(f.name == "matricule" for f in Utilisateur._meta.get_fields())
        nouveaux = []
        for i in range(len(existants), nombre):
            utilisateur = Utilisateur(
                username=f"charge_u{i:04d}",
                email=f"charge_u{i:04d}@charge.test",
                first_name="Agent",
                last_name=f"Charge {i}",
                password=mot_de_passe,
                service=services[i % len(services)],
            )
            if a_matricule:
                utilisateur.matricule = f"CH{i:05d}"
            nouveaux.append(utilisateur)
        Utilisateur.objects.bulk_create(nouveaux)
        tous = list(Utilisateur.objects.filter(username__startswith="charge_u"))
        for i, utilisateur in enumerate(tous):
            role = roles.AGENT_JURIDIQUE if i % 10 == 0 else roles.AGENT_APMF
            roles.attribuer_role(utilisateur, role)
        return tous

    def _mots_cles(self):
        mots = [MotCle(libelle=f"charge-{i:03d}") for i in range(150)]
        MotCle.objects.bulk_create(mots, ignore_conflicts=True)
        return list(MotCle.objects.filter(libelle__startswith="charge-"))

    # ------------------------------------------------------------------ documents

    def _lot(self, debut, fin, ref, rng):
        maintenant = timezone.now()
        resp, agent_jur = ref["resp"], ref["juridique"]
        documents, infos = [], []
        for i in range(debut, fin):
            juridique = rng.random() < ref["part_juridique"]
            publie = juridique and rng.random() < 0.75
            annee = rng.randint(2015, 2026)
            type_texte = rng.choice(ref["types_texte"]) if juridique else None
            if publie:
                niveau = ref["niveaux"]["public"]
            else:
                niveau = ref["niveaux"][
                    rng.choices(["public", "interne", "confidentiel", "restreint"], [5, 70, 20, 5])[0]
                ]
            numero = f"{annee}-{i:06d}"
            theme = rng.choice(THEMES)
            if juridique:
                titre = f"[charge] {type_texte.libelle} n° {numero} relatif à la {theme}"
                reference = f"{type_texte.libelle} n° {numero}"
            else:
                type_ged = rng.choice(ref["types_ged"])
                titre = f"[charge] {type_ged.libelle} {numero} : {theme}"
                reference = f"REF-{i:06d}"
            langue = ref["langues"][rng.choices(["fr", "mg", "en"], [90, 7, 3])[0]]
            proprietaire = rng.choice(ref["pool"])
            documents.append(
                Document(
                    titre=titre,
                    description=f"Document de charge n° {i} sur la {theme}.",
                    type_document=ref["type_juridique"] if juridique else type_ged,
                    categorie=rng.choice(ref["categories"]),
                    service=proprietaire.service,
                    proprietaire=proprietaire,
                    auteur=proprietaire.get_full_name(),
                    niveau_confidentialite=niveau,
                    langue=langue,
                    source=SOURCE if juridique else "",
                    reference=reference,
                    date_document=_date_aleatoire(rng),
                    est_juridique=juridique,
                    etat_cycle=Document.EtatCycle.ACTIF,
                )
            )
            infos.append(
                {"i": i, "juridique": juridique, "publie": publie, "annee": annee,
                 "type_texte": type_texte, "numero": numero, "theme": theme}
            )
        Document.objects.bulk_create(documents)

        versions = []
        for document, info in zip(documents, infos):
            nombre = 2 if (not info["publie"] and rng.random() < 0.3) else 1
            for numero in range(1, nombre + 1):
                sha = hashlib.sha256(f"{document.public_id}-{numero}".encode()).hexdigest()
                valeurs = dict(
                    document=document,
                    numero=numero,
                    fichier_chemin=f"charge/{document.pk % 100:02d}/{sha[:24]}",
                    nom_original=f"document-{info['i']}.pdf",
                    mime="application/pdf",
                    taille_octets=rng.randint(20_000, 4_000_000),
                    sha256=sha,
                    auteur=document.proprietaire,
                    motif="Dépôt initial" if numero == 1 else "Révision",
                    est_original=(numero == 1),
                )
                if info["publie"] and numero == 1:
                    valeurs.update(
                        statut=ref["statut_version_validee"],
                        validateur=resp,
                        date_validation=maintenant,
                    )
                versions.append(Version(**valeurs))
        Version.objects.bulk_create(versions)

        courante, premiere = {}, {}
        for version in versions:
            if version.numero == 1:
                premiere[version.document_id] = version
            courante[version.document_id] = version
        for document in documents:
            document.version_courante = courante[document.pk]
        Document.objects.bulk_update(documents, ["version_courante"])

        contenus = [
            ContenuIndexe(
                version=version,
                texte_natif=_texte(rng, f"ref{(version.document_id + version.numero) % 5000:04d}"),
                indexe_le=maintenant,
            )
            for version in versions
        ]
        ContenuIndexe.objects.bulk_create(contenus)

        liens = Document.mots_cles.through
        ref_mots = ref["mots_cles"]
        liens.objects.bulk_create(
            [
                liens(document_id=document.pk, motcle_id=mot.pk)
                for document in documents
                for mot in rng.sample(ref_mots, 2)
            ]
        )

        textes, histoire, publications = [], [], []
        for document, info in zip(documents, infos):
            if not info["juridique"]:
                continue
            publie = info["publie"]
            if publie:
                code = rng.choices(
                    ["en_vigueur", "modifie", "abroge", "remplace", "suspendu"], [60, 15, 15, 5, 5]
                )[0]
            else:
                code = rng.choice(["projet", "non_verifie", "a_verifier"])
            statut = ref["statuts"][code]
            date_texte = _date_aleatoire(rng, 60, 3000)
            date_pub = date_texte + timedelta(days=rng.randint(1, 15))
            date_vigueur = date_pub + timedelta(days=rng.randint(0, 30))
            texte = TexteJuridique(
                document=document,
                type_texte=info["type_texte"],
                numero=info["numero"],
                annee=info["annee"],
                titre_officiel=document.titre[:500],
                objet=f"Texte de charge relatif à la {info['theme']} dans les ports de Madagascar.",
                date_texte=date_texte,
                date_publication=date_pub,
                date_entree_vigueur=date_vigueur,
                autorite=rng.choice(ref["autorites"]),
                domaine=rng.choice(ref["domaines"]),
                langue=document.langue,
                source=SOURCE,
                reference_publication=f"JO (charge) du {date_pub:%d/%m/%Y}",
                statut=statut,
                version_originale=premiere[document.pk],
                date_derniere_verification=date.today(),
                verifie_par=resp,
                cree_par=agent_jur,
            )
            textes.append(texte)
            histoire.append((texte, statut, date_vigueur, publie))
            if publie:
                publications.append(
                    Publication(
                        document=document,
                        version=premiere[document.pk],
                        etat=Publication.Etat.PUBLIE,
                        publie_par=resp,
                        date_publication=maintenant
                        - timedelta(days=rng.randint(0, 720), seconds=rng.randint(0, 86399)),
                    )
                )
        TexteJuridique.objects.bulk_create(textes)
        StatutHistorique.objects.bulk_create(
            [
                StatutHistorique(
                    texte=texte,
                    statut=statut,
                    date_effet_debut=debut_effet,
                    propose_par=agent_jur,
                    valide_par=resp if valide else None,
                    date_validation=maintenant if valide else None,
                    motif="Chargement de test",
                )
                for texte, statut, debut_effet, valide in histoire
            ]
        )
        Publication.objects.bulk_create(publications)

    # ------------------------------------------------------------------ relations

    def _relations(self, nombre, ref, rng):
        textes = list(
            TexteJuridique.objects.filter(
                document__publications__etat=Publication.Etat.PUBLIE
            ).values_list("pk", flat=True)
        )
        types = list(TypeRelation.objects.filter(actif=True, est_principal=True))
        if len(textes) < 2 or not types:
            self.stdout.write("Relations : pas assez de textes publiés ou de types de relation.")
            return
        existantes = set(
            RelationJuridique.objects.values_list("texte_source_id", "texte_cible_id")
        )
        maintenant = timezone.now()
        relations = []
        essais = 0
        while len(relations) < nombre and essais < nombre * 10:
            essais += 1
            source, cible = rng.sample(textes, 2)
            if (source, cible) in existantes or (cible, source) in existantes:
                continue
            existantes.add((source, cible))
            relations.append(
                RelationJuridique(
                    texte_source_id=source,
                    texte_cible_id=cible,
                    type_relation=rng.choice(types),
                    cree_par=ref["juridique"],
                    valide_par=ref["resp"],
                    date_validation=maintenant,
                )
            )
        RelationJuridique.objects.bulk_create(relations, ignore_conflicts=True)
        self.stdout.write(f"Relations juridiques créées : {len(relations)}")

    # ------------------------------------------------------------------ bilan

    def _bilan(self, debut):
        self.stdout.write("\n--- Bilan ---")
        for libelle, comptage in (
            ("Documents", Document.objects.count()),
            ("Versions", Version.objects.count()),
            ("Textes juridiques", TexteJuridique.objects.count()),
            ("Publications actives", Publication.objects.filter(etat=Publication.Etat.PUBLIE).count()),
            ("Contenus indexés", ContenuIndexe.objects.count()),
            ("Relations juridiques", RelationJuridique.objects.count()),
            ("Utilisateurs", Utilisateur.objects.count()),
            ("Visibles sur le portail public", documents_publics().count()),
        ):
            self.stdout.write(f"{libelle:<34} {comptage}")
        self.stdout.write(f"Durée : {time.perf_counter() - debut:.0f} s")
        self.stdout.write(
            "Comptes de mesure : charge_agent, charge_juridique, charge_resp, charge_admin "
            f"(mot de passe : {MOT_DE_PASSE})"
        )