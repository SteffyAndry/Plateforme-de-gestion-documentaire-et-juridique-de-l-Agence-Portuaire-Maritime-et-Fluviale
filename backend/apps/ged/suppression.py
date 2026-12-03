import re

from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.utils import timezone

from apps.accounts import roles
from apps.ged import fichiers
from apps.ged.models import FichierPurgeEnAttente, Version
from apps.juridique.models import RelationJuridique, TexteJuridique
from apps.publication.models import Publication


class SuppressionDefinitiveRefusee(Exception):
    """Une condition obligatoire de purge definitive n'est pas satisfaite."""



def _instantane_texte_relation(texte):
    document = texte.document

    return {
        "texte_public_id": str(texte.public_id),
        "document_public_id": str(document.public_id),
        "document_titre": document.titre,
        "numero": texte.numero,
        "titre_officiel": texte.titre_officiel,
    }


def _instantane_relation_juridique(relation):
    return {
        "relation_id": relation.pk,
        "texte_source": _instantane_texte_relation(relation.texte_source),
        "texte_cible": _instantane_texte_relation(relation.texte_cible),
        "type_relation": {
            "code": relation.type_relation.code,
            "libelle": relation.type_relation.libelle,
        },
        "date_effet": (
            relation.date_effet.isoformat()
            if relation.date_effet
            else None
        ),
        "precision": relation.precision,
        "cree_par_id": relation.cree_par_id,
        "cree_par": relation.cree_par.get_username(),
        "valide_par_id": relation.valide_par_id,
        "valide_par": (
            relation.valide_par.get_username()
            if relation.valide_par_id
            else None
        ),
        "date_validation": (
            relation.date_validation.isoformat()
            if relation.date_validation
            else None
        ),
        "created_at": (
            relation.created_at.isoformat()
            if relation.created_at
            else None
        ),
    }


def verifier_eligibilite(
    document,
    acteur,
    motif,
    *,
    inclure_fichiers=False,
    inclure_relations=False,
    verrouiller_relations=False,
):
    """
    Controle les protections de securite et d'integrite avant une purge.

    Condition metier prealable : toutes les publications doivent etre retirees.
    La regle et l'echeance de conservation ne bloquent plus la purge.
    Les relations sont photographiees pour etre conservees dans l'audit.
    """

    if roles.RESPONSABLE_JURIDIQUE not in roles.roles_de(acteur):
        raise PermissionDenied(
            "Seul le Responsable Juridique peut demander une suppression definitive."
        )

    motif = (motif or "").strip()

    if not motif:
        raise SuppressionDefinitiveRefusee(
            "Le motif de suppression est obligatoire."
        )

    if len(motif) > 2000:
        raise SuppressionDefinitiveRefusee(
            "Le motif ne doit pas depasser 2000 caracteres."
        )

    # CONDITION METIER : toutes les publications doivent etre retirees.
    publications_actives = Publication.objects.filter(
        document_id=document.pk
    ).exclude(
        etat=Publication.Etat.RETIRE
    )

    if publications_actives.exists():
        raise SuppressionDefinitiveRefusee(
            "Une publication est encore active ou suspendue. "
            "Retirez d'abord toutes les publications."
        )

    # La fiche reste soumise au controle de coherence avec la nature du document.
    requete_texte = TexteJuridique.objects.filter(document_id=document.pk)

    if verrouiller_relations:
        requete_texte = requete_texte.select_for_update()

    texte = requete_texte.first()

    if document.est_juridique and texte is None:
        raise SuppressionDefinitiveRefusee(
            "La fiche juridique du document est absente."
        )

    if not document.est_juridique and texte is not None:
        raise SuppressionDefinitiveRefusee(
            "Un document non juridique est associe a une fiche juridique. "
            "Faites examiner cette incoherence avant la purge."
        )

    # Photographier et, pour la purge, verrouiller les relations.
    relations = []

    if texte is not None:
        requete_relations = RelationJuridique.objects.filter(
            Q(texte_source_id=texte.pk)
            | Q(texte_cible_id=texte.pk)
        ).order_by("pk")

        if verrouiller_relations:
            identifiants = list(
                requete_relations.select_for_update().values_list(
                    "pk",
                    flat=True,
                )
            )

            requete_relations = RelationJuridique.objects.filter(
                pk__in=identifiants
            ).order_by("pk")

        relations = list(
            requete_relations.select_related(
                "texte_source__document",
                "texte_cible__document",
                "type_relation",
                "cree_par",
                "valide_par",
            ).order_by("pk")
        )

    relations_auditees = [
        _instantane_relation_juridique(relation)
        for relation in relations
    ]

    # Verifier les versions et les fichiers physiques.
    versions = list(
        Version.objects.filter(
            document_id=document.pk
        ).order_by("numero")
    )

    if not versions:
        raise SuppressionDefinitiveRefusee(
            "Aucune version a archiver dans la file de purge."
        )

    chemins = {}
    fichiers_absents = []

    for version in versions:
        chemin_stocke = version.fichier_chemin or ""
        relatif = chemin_stocke.strip()
        empreinte = (version.sha256 or "").strip().lower()

        if chemin_stocke != relatif:
            raise SuppressionDefinitiveRefusee(
                f"Le chemin de la version {version.numero} "
                "contient des espaces peripheriques."
            )

        if not relatif:
            raise SuppressionDefinitiveRefusee(
                f"Le chemin du fichier de la version {version.numero} est vide."
            )

        if not re.fullmatch(r"[0-9a-f]{64}", empreinte):
            raise SuppressionDefinitiveRefusee(
                f"L'empreinte SHA-256 de la version {version.numero} est invalide."
            )

        try:
            chemin_absolu = fichiers.chemin_absolu(relatif)
        except fichiers.FichierRefuse as erreur:
            raise SuppressionDefinitiveRefusee(
                f"Chemin de stockage refuse pour la version {version.numero}."
            ) from erreur

        precedente = chemins.get(relatif)

        if precedente is not None and precedente != empreinte:
            raise SuppressionDefinitiveRefusee(
                "Un meme chemin de stockage possede plusieurs empreintes SHA-256."
            )

        # Garder tous les chemins dans la photographie comparée au moteur SQL.
        chemins[relatif] = empreinte

        if not chemin_absolu.exists():
            fichiers_absents.append({
                "numero_version": version.numero,
                "chemin": relatif,
                "sha256_enregistree": empreinte,
                "etat": "ABSENT_NON_VERIFIABLE",
            })
            continue

        if not chemin_absolu.is_file():
            raise SuppressionDefinitiveRefusee(
                f"Le chemin de la version {version.numero} "
                "n'est pas un fichier ordinaire."
            )

        # Un fichier présent doit toujours correspondre à son SHA-256.
        if not fichiers.empreinte_conforme(relatif, empreinte):
            raise SuppressionDefinitiveRefusee(
                f"Le SHA-256 du fichier de la version {version.numero} "
                "ne correspond pas."
            )

    # Un fichier utilise par un autre document ne peut jamais etre purge.
    if chemins:
        partage = Version.objects.filter(
            fichier_chemin__in=list(chemins)
        ).exclude(
            document_id=document.pk
        ).exists()

        if partage:
            raise SuppressionDefinitiveRefusee(
                "Au moins un fichier est encore reference par un autre document."
            )

    # Eviter un double ajout dans la file de nettoyage.
    if chemins and FichierPurgeEnAttente.objects.filter(
        chemin__in=list(chemins)
    ).exists():
        raise SuppressionDefinitiveRefusee(
            "Un fichier de ce document est deja present dans la file de purge."
        )

    regle = document.regle_conservation
    echeance = document.conservation_jusqua

    resultat = {
        "document_public_id": str(document.public_id),
        "nombre_versions": len(versions),
        "nombre_fichiers": len(chemins),
        "taille_totale_octets": sum(
            (v.taille_octets or 0) for v in versions
        ),
        "regle_conservation": regle.code if regle is not None else None,
        "conservation_jusqua": echeance.isoformat() if echeance else None,
        "nombre_relations_juridiques": len(relations_auditees),
        "motif": motif,
    }

    if inclure_fichiers:
        resultat["_fichiers_sha256"] = dict(chemins)
        resultat["_fichiers_absents"] = list(fichiers_absents)

    if inclure_relations:
        resultat["_relations_juridiques"] = relations_auditees

    return resultat


def diagnostiquer_eligibilite(document, acteur):
    """
    Diagnostic non destructif.

    Les publications non retirees constituent le blocage metier.
    Les autres controles portent sur l'autorisation, la coherence et
    l'integrite technique de la purge.
    """

    if roles.RESPONSABLE_JURIDIQUE not in roles.roles_de(acteur):
        raise PermissionDenied(
            "Seul le Responsable Juridique peut consulter ce diagnostic."
        )

    controles = []

    def ajouter(code, libelle, ok, detail):
        controles.append({
            "code": code,
            "libelle": libelle,
            "ok": bool(ok),
            "detail": str(detail),
        })

    ajouter(
        "role",
        "Autorisation",
        True,
        "Role Responsable juridique verifie.",
    )

    ajouter(
        "document_juridique",
        "Nature du document",
        True,
        (
            "Document juridique."
            if document.est_juridique
            else "Document GED standard."
        ),
    )

    nombre_publications = Publication.objects.filter(
        document_id=document.pk
    ).exclude(
        etat=Publication.Etat.RETIRE
    ).count()

    ajouter(
        "publications",
        "Retrait des publications",
        nombre_publications == 0,
        (
            "Toutes les publications sont retirees."
            if nombre_publications == 0
            else (
                f"{nombre_publications} publication(s) active(s) ou suspendue(s) "
                "doivent etre retirees avant la suppression."
            )
        ),
    )

    texte = TexteJuridique.objects.filter(
        document_id=document.pk
    ).first()

    fiche_coherente = (
        texte is not None if document.est_juridique else texte is None
    )

    if document.est_juridique and texte is None:
        detail_fiche = (
            "Fiche juridique absente : l'integrite du document juridique "
            "doit etre retablie."
        )
    elif not document.est_juridique and texte is not None:
        detail_fiche = (
            "Incoherence : un document standard possede une fiche juridique."
        )
    elif texte is not None:
        detail_fiche = "La fiche juridique est presente et coherente."
    else:
        detail_fiche = (
            "Aucune fiche juridique n'est requise pour ce document standard."
        )

    ajouter(
        "fiche_juridique",
        "Coherence de la fiche juridique",
        fiche_coherente,
        detail_fiche,
    )

    nombre_relations = 0

    if texte is not None:
        nombre_relations = RelationJuridique.objects.filter(
            Q(texte_source_id=texte.pk)
            | Q(texte_cible_id=texte.pk)
        ).count()

    ajouter(
        "relations_juridiques",
        "Relations juridiques",
        True,
        (
            "Aucune relation juridique associee."
            if nombre_relations == 0
            else (
                f"{nombre_relations} relation(s) seront photographiees dans "
                "le journal d'audit puis supprimees. Les autres textes et "
                "documents resteront intacts."
            )
        ),
    )

    versions = list(
        Version.objects.filter(
            document_id=document.pk
        ).order_by("numero")
    )

    chemins = {}
    erreurs_fichiers = []
    fichiers_absents = []

    if not versions:
        erreurs_fichiers.append(
            "Aucune version de fichier enregistree pour ce document."
        )

    for version in versions:
        chemin_stocke = version.fichier_chemin or ""
        relatif = chemin_stocke.strip()
        empreinte = (version.sha256 or "").strip().lower()

        if chemin_stocke != relatif:
            erreurs_fichiers.append(
                f"Le chemin de la version {version.numero} "
                "contient des espaces peripheriques."
            )
            continue

        if not relatif:
            erreurs_fichiers.append(
                f"Le chemin du fichier de la version {version.numero} est vide."
            )
            continue

        if not re.fullmatch(r"[0-9a-f]{64}", empreinte):
            erreurs_fichiers.append(
                f"L'empreinte SHA-256 de la version {version.numero} est invalide."
            )
            continue

        try:
            chemin_absolu = fichiers.chemin_absolu(relatif)

            precedente = chemins.get(relatif)
            if precedente is not None and precedente != empreinte:
                erreurs_fichiers.append(
                    "Un meme chemin possede plusieurs empreintes SHA-256."
                )
                continue

            # Le chemin et son empreinte restent suivis même si le fichier
            # physique a déjà disparu : le moteur SQL doit les archiver.
            chemins[relatif] = empreinte

            if not chemin_absolu.exists():
                fichiers_absents.append({
                    "numero_version": version.numero,
                    "chemin": relatif,
                    "sha256_enregistree": empreinte,
                    "etat": "ABSENT_NON_VERIFIABLE",
                })
                continue

            if not chemin_absolu.is_file():
                erreurs_fichiers.append(
                    f"Le chemin de la version {version.numero} "
                    "n'est pas un fichier ordinaire."
                )
                continue

            if not fichiers.empreinte_conforme(relatif, empreinte):
                erreurs_fichiers.append(
                    f"Le SHA-256 de la version {version.numero} ne correspond pas."
                )
                continue

        except Exception:
            erreurs_fichiers.append(
                f"Le chemin ou le fichier de la version {version.numero} "
                "n'a pas pu etre verifie."
            )
            continue

    ajouter(
        "fichiers",
        "Fichiers et empreintes SHA-256",
        len(erreurs_fichiers) == 0,
        (
            " ".join(erreurs_fichiers)
            if erreurs_fichiers
            else (
                (
                    f"{len(chemins)} fichier(s) reference(s) ; "
                    f"{len(fichiers_absents)} version(s) avec fichier physique absent. "
                    "Leur SHA-256 enregistree est conservee mais ne peut pas etre "
                    "verifiee physiquement. Ces chemins restent admissibles a la purge."
                )
                if fichiers_absents
                else (
                    f"{len(chemins)} fichier(s) present(s) "
                    "et empreintes SHA-256 conformes."
                )
            )
        ),
    )

    fichier_partage = False

    if chemins:
        fichier_partage = Version.objects.filter(
            fichier_chemin__in=list(chemins)
        ).exclude(
            document_id=document.pk
        ).exists()

    ajouter(
        "partage",
        "Partage des fichiers",
        not fichier_partage,
        (
            "Aucun fichier n'est partage avec un autre document."
            if not fichier_partage
            else "Au moins un fichier est encore reference par un autre document."
        ),
    )

    nombre_en_attente = 0

    if chemins:
        nombre_en_attente = FichierPurgeEnAttente.objects.filter(
            chemin__in=list(chemins)
        ).count()

    ajouter(
        "file_purge",
        "File de nettoyage",
        nombre_en_attente == 0,
        (
            "Aucun fichier de ce document n'est deja en attente de purge."
            if nombre_en_attente == 0
            else (
                f"{nombre_en_attente} entree(s) existent deja "
                "dans la file de nettoyage."
            )
        ),
    )

    recommandations = {
        "publications": (
            "Retirer chaque publication active ou suspendue par la procedure officielle.",
            "Responsable juridique et service habilite des publications.",
        ),
        "fiche_juridique": (
            "Faire verifier et corriger la coherence de la fiche juridique.",
            "Service juridique et Responsable juridique.",
        ),
        "fichiers": (
            "Faire examiner les versions, restaurer les fichiers depuis une source fiable "
            "si necessaire et verifier de nouveau les empreintes.",
            "Equipe GED habilitee et responsable technique du stockage.",
        ),
        "partage": (
            "Identifier les autres documents qui utilisent le meme fichier. "
            "Ne jamais supprimer les donnees d'un autre document.",
            "Equipe GED habilitee.",
        ),
        "file_purge": (
            "Faire examiner l'entree deja presente dans la file de nettoyage. "
            "Ne pas la supprimer manuellement.",
            "Equipe technique chargee du nettoyage.",
        ),
    }

    for controle in controles:
        if controle["ok"]:
            controle["action_recommandee"] = (
                "Aucune action requise : ce controle est satisfait."
            )
            controle["intervention_requise"] = (
                "Aucune intervention supplementaire pour ce controle."
            )
        else:
            action, intervention = recommandations.get(
                controle["code"],
                (
                    "Faire examiner ce blocage.",
                    "Responsable juridique et service habilite.",
                ),
            )
            controle["action_recommandee"] = action
            controle["intervention_requise"] = intervention

    blocages = [
        controle for controle in controles
        if not controle["ok"]
    ]

    eligible = len(blocages) == 0

    return {
        "eligible": eligible,
        "detail": (
            "Les publications sont retirees et les controles d'integrite sont satisfaits."
            if eligible
            else (
                f"{len(blocages)} controle(s) bloquant(s) "
                "empechent la suppression definitive."
            )
        ),
        "checks": controles,
        "nombre_versions": len(versions),
        "nombre_fichiers": len(chemins),
    }
