from django.db import migrations
from django.utils.text import slugify

TYPES_TEXTE = [
    ("constitution", "Constitution"),
    ("loi", "Loi"),
    ("ordonnance", "Ordonnance"),
    ("decret", "Décret"),
    ("arrete", "Arrêté"),
    ("circulaire", "Circulaire"),
    ("decision", "Décision"),
    ("instruction", "Instruction"),
    ("reglement", "Règlement"),
    ("traite", "Traité"),
    ("convention", "Convention"),
    ("texte_international", "Texte international"),
    ("autre", "Autre"),
]

# (code, libellé, autorise_publication, est_applicable)
STATUTS = [
    ("projet", "Projet", False, False),
    ("publie", "Publié", True, False),
    ("en_vigueur", "En vigueur", True, True),
    ("partiellement_en_vigueur", "Partiellement en vigueur", True, True),
    ("modifie", "Modifié", True, True),
    ("abroge", "Abrogé", True, False),
    ("remplace", "Remplacé", True, False),
    ("suspendu", "Suspendu", True, False),
    ("non_verifie", "Non vérifié", False, False),
    ("a_verifier", "À vérifier", False, False),
]

# (code, libellé, principal, code inverse, effet sur statut)
RELATIONS = [
    ("modifie", "modifie", True, "est_modifie_par", True),
    ("est_modifie_par", "est modifié par", False, "modifie", False),
    ("abroge", "abroge", True, "est_abroge_par", True),
    ("est_abroge_par", "est abrogé par", False, "abroge", False),
    ("remplace", "remplace", True, "est_remplace_par", True),
    ("est_remplace_par", "est remplacé par", False, "remplace", False),
    ("complete", "complète", True, "est_complete_par", False),
    ("est_complete_par", "est complété par", False, "complete", False),
    ("applique", "applique", True, "est_applique_par", False),
    ("est_applique_par", "est appliqué par", False, "applique", False),
    ("renvoie_a", "renvoie à", True, None, False),
    ("cite", "cite", True, None, False),
    ("transpose", "transpose", True, None, False),
    ("decoule_de", "découle de", True, None, False),
]

# (code, libellé, rang)
NIVEAUX = [
    ("public", "Public", 1),
    ("interne", "Interne", 2),
    ("confidentiel", "Confidentiel", 3),
    ("restreint", "Restreint", 4),
]

CATEGORIES = {
    "Juridique": [
        "Lois", "Ordonnances", "Décrets", "Arrêtés", "Circulaires",
        "Décisions", "Conventions", "Traités",
    ],
    "Administratif": [
        "Notes", "Courriers", "Décisions administratives", "Procédures",
        "Rapports", "Procès-verbaux",
    ],
    "Contractuel": [
        "Contrats", "Conventions", "Marchés", "Cahiers des charges", "Avenants",
    ],
    "Institutionnel": [
        "Organigrammes", "Rapports d'activité", "Plans", "Programmes",
        "Documents stratégiques",
    ],
    "Contentieux": [
        "Dossiers", "Requêtes", "Conclusions", "Décisions", "Correspondances",
        "Pièces justificatives",
    ],
}

TYPES_DOCUMENT = [
    ("texte_juridique", "Texte juridique"),
    ("note", "Note"),
    ("courrier", "Courrier"),
    ("rapport", "Rapport"),
    ("procedure", "Procédure"),
    ("proces_verbal", "Procès-verbal"),
    ("contrat", "Contrat"),
    ("convention", "Convention"),
    ("marche", "Marché"),
    ("avenant", "Avenant"),
    ("cahier_des_charges", "Cahier des charges"),
    ("avis_juridique", "Avis juridique"),
    ("document_technique", "Document technique"),
    ("document_institutionnel", "Document institutionnel"),
    ("autre", "Autre"),
]

LANGUES = [("fr", "Français"), ("mg", "Malagasy"), ("en", "Anglais")]

# Valeurs de départ à valider par le Service juridique ; modifiables dans l'administration.
AUTORITES = [
    ("presidence_republique", "Présidence de la République"),
    ("primature", "Primature"),
    ("assemblee_nationale", "Assemblée nationale"),
    ("senat", "Sénat"),
    ("ministere_transports", "Ministère chargé des Transports"),
    ("apmf_direction_generale", "Direction générale de l'APMF"),
]

DOMAINES = [
    ("exploitation_portuaire", "Exploitation portuaire"),
    ("redevances_tarifs", "Redevances et tarifs"),
    ("surete_portuaire", "Sûreté portuaire"),
    ("navigation_pilotage", "Navigation et pilotage"),
    ("environnement", "Environnement"),
    ("marches_publics", "Marchés publics"),
    ("ressources_humaines", "Ressources humaines"),
]

# (code, libellé, durée en mois, sort final) : durées à valider (cahier des charges, art. 49)
REGLES_CONSERVATION = [
    ("definitive", "Conservation définitive", None, "ARCHIVAGE"),
    ("10_ans", "10 ans puis examen", 120, "EXAMEN"),
    ("5_ans", "5 ans puis examen", 60, "EXAMEN"),
]


def charger(apps, schema_editor):
    def modele(nom):
        return apps.get_model("referentiels", nom)

    for ordre, (code, libelle) in enumerate(TYPES_TEXTE, start=1):
        modele("TypeTexte").objects.get_or_create(
            code=code, defaults={"libelle": libelle, "ordre": ordre}
        )

    for ordre, (code, libelle, publiable, applicable) in enumerate(STATUTS, start=1):
        modele("StatutJuridique").objects.get_or_create(
            code=code,
            defaults={
                "libelle": libelle,
                "ordre": ordre,
                "autorise_publication": publiable,
                "est_applicable": applicable,
            },
        )

    TypeRelation = modele("TypeRelation")
    for ordre, (code, libelle, principal, _inverse, effet) in enumerate(RELATIONS, start=1):
        TypeRelation.objects.get_or_create(
            code=code,
            defaults={
                "libelle": libelle,
                "ordre": ordre,
                "est_principal": principal,
                "effet_sur_statut": effet,
            },
        )
    for code, _libelle, _principal, code_inverse, _effet in RELATIONS:
        if code_inverse:
            TypeRelation.objects.filter(code=code, inverse__isnull=True).update(
                inverse=TypeRelation.objects.get(code=code_inverse)
            )

    for code, libelle, rang in NIVEAUX:
        modele("NiveauConfidentialite").objects.get_or_create(
            code=code, defaults={"libelle": libelle, "rang": rang, "ordre": rang}
        )

    Categorie = modele("Categorie")
    for ordre_parent, (parent_libelle, enfants) in enumerate(CATEGORIES.items(), start=1):
        code_parent = slugify(parent_libelle)
        parent, _ = Categorie.objects.get_or_create(
            code=code_parent, defaults={"libelle": parent_libelle, "ordre": ordre_parent}
        )
        for ordre, libelle in enumerate(enfants, start=1):
            Categorie.objects.get_or_create(
                code=f"{code_parent}-{slugify(libelle)}",
                defaults={"libelle": libelle, "parent": parent, "ordre": ordre},
            )

    for ordre, (code, libelle) in enumerate(TYPES_DOCUMENT, start=1):
        modele("TypeDocument").objects.get_or_create(
            code=code, defaults={"libelle": libelle, "ordre": ordre}
        )

    for ordre, (code, libelle) in enumerate(LANGUES, start=1):
        modele("Langue").objects.get_or_create(
            code=code, defaults={"libelle": libelle, "ordre": ordre}
        )

    for ordre, (code, libelle) in enumerate(AUTORITES, start=1):
        modele("Autorite").objects.get_or_create(
            code=code, defaults={"libelle": libelle, "ordre": ordre}
        )

    for ordre, (code, libelle) in enumerate(DOMAINES, start=1):
        modele("Domaine").objects.get_or_create(
            code=code, defaults={"libelle": libelle, "ordre": ordre}
        )

    for ordre, (code, libelle, duree, sort_final) in enumerate(REGLES_CONSERVATION, start=1):
        modele("RegleConservation").objects.get_or_create(
            code=code,
            defaults={
                "libelle": libelle,
                "ordre": ordre,
                "duree_mois": duree,
                "sort_final": sort_final,
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        ("referentiels", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(charger, migrations.RunPython.noop),
    ]
