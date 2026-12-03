import json
import uuid

from django.core.exceptions import PermissionDenied
from django.db import connection, transaction

from apps.accounts import roles
from apps.audit.models import AuditLog
from apps.audit.services import journaliser
from apps.ged.models import (
    Document,
    FichierPurgeEnAttente,
    Version,
)
from apps.ged.securite_purge import signer_autorisation
from apps.ged.suppression import (
    SuppressionDefinitiveRefusee,
    verifier_eligibilite,
)
from apps.juridique.models import (
    RelationJuridique,
    StatutHistorique,
    TexteJuridique,
)
from apps.notifications.evenements import declencher_suppression
from apps.publication.models import Publication
from apps.referentiels.models import RegleConservation
from apps.workflow.models import WorkflowInstance


def supprimer_definitivement(
    document_id,
    acteur,
    motif,
    request=None,
):
    """
    Orchestre la suppression définitive d'un document juridique.

    Toutes les opérations SQL, notifications et écritures d'audit
    appartiennent à une seule transaction.

    Les fichiers physiques ne sont jamais effacés ici.
    Ils sont seulement placés dans FichierPurgeEnAttente.
    """

    if roles.RESPONSABLE_JURIDIQUE not in roles.roles_de(acteur):
        raise PermissionDenied(
            "Seul le Responsable Juridique peut supprimer définitivement un document."
        )

    motif = (motif or "").strip()

    if not motif:
        raise SuppressionDefinitiveRefusee(
            "Le motif de suppression est obligatoire."
        )

    if len(motif) > 2000:
        raise SuppressionDefinitiveRefusee(
            "Le motif ne doit pas dépasser 2000 caractères."
        )

    with transaction.atomic():
        # Le verrou est pris par une fonction SECURITY DEFINER dédiée.
        # Le rôle applicatif n'a pas besoin de verrouiller directement la table.
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT public.ged_verrouiller_purge_versions()"
            )

        try:
            document = Document.objects.select_for_update().get(pk=document_id)
        except Document.DoesNotExist:
            raise SuppressionDefinitiveRefusee(
                "Le document demandé est introuvable."
            )

        public_id = document.public_id

        # Vérification complète, y compris existence physique et SHA-256.
        # Le détail privé des fichiers sert à comparer la file SQL après purge.
        eligibilite = verifier_eligibilite(
            document,
            acteur,
            motif,
            inclure_fichiers=True,
            inclure_relations=True,
            verrouiller_relations=True,
        )

        fichiers_verifies = eligibilite.pop("_fichiers_sha256")
        fichiers_absents = eligibilite.pop("_fichiers_absents", [])
        relations_auditees = eligibilite.pop("_relations_juridiques")

        # La notification doit être créée avant la suppression de la fiche.
        # Elle n'enregistre volontairement aucun lien vers le document.
        notifications = declencher_suppression(
            document,
            acteur,
            motif,
        )

        nonce = uuid.uuid4()

        with connection.cursor() as cursor:
            cursor.execute("SELECT txid_current()")
            transaction_id = int(cursor.fetchone()[0])

        signature = signer_autorisation(
            transaction_id,
            document.pk,
            public_id,
            acteur.pk,
            nonce,
        )

        # Le moteur PostgreSQL :
        # - verrouille la table des versions avant ses contrôles ;
        # - recontrôle le rôle, la règle, les échéances et les relations ;
        # - vérifie la signature liée à cette transaction ;
        # - détache les archives ;
        # - met les fichiers en attente ;
        # - supprime les données GED ciblées.
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT public.ged_purger_document(
                    %s, %s, %s, %s, %s, %s
                )
                """,
                [
                    document.pk,
                    public_id,
                    acteur.pk,
                    nonce,
                    signature,
                    motif,
                ],
            )
            resultat_sql = cursor.fetchone()[0]

        if isinstance(resultat_sql, str):
            resultat_sql = json.loads(resultat_sql)

        if not isinstance(resultat_sql, dict):
            raise SuppressionDefinitiveRefusee(
                "Le moteur SQL n'a pas retourné un résultat exploitable."
            )

        if int(resultat_sql.get("nombre_relations_supprimees", -1)) != len(relations_auditees):
            raise SuppressionDefinitiveRefusee(
                "Le nombre de relations juridiques supprimees ne correspond pas "
                "a la photographie d'audit. Transaction annulee."
            )

        # Comparaison de la file SQL avec les fichiers réellement vérifiés
        # par Python avant l'appel au moteur.
        lignes_file = FichierPurgeEnAttente.objects.filter(
            document_public_id=public_id
        ).values_list("chemin", "sha256")

        fichiers_en_attente = {
            chemin: empreinte
            for chemin, empreinte in lignes_file
        }

        if fichiers_en_attente != fichiers_verifies:
            raise SuppressionDefinitiveRefusee(
                "Les fichiers placés en attente ne correspondent pas "
                "aux fichiers vérifiés avant la purge. Transaction annulée."
            )

        if int(resultat_sql.get("nombre_versions", -1)) != eligibilite["nombre_versions"]:
            raise SuppressionDefinitiveRefusee(
                "Le nombre de versions a changé pendant la purge. Transaction annulée."
            )

        if int(resultat_sql.get("nombre_fichiers_en_attente", -1)) != len(fichiers_verifies):
            raise SuppressionDefinitiveRefusee(
                "Le nombre de fichiers en attente est incohérent. Transaction annulée."
            )

        # Le document n'existe plus : l'audit conserve son identité publique
        # sous forme de texte, sans FK vers le document supprimé.
        ancienne_valeur = {
            "titre": document.titre,
            "reference": document.reference,
            "document_public_id": str(public_id),
            "regle_conservation": eligibilite["regle_conservation"],
            "conservation_jusqua": eligibilite["conservation_jusqua"],
            "nombre_versions": eligibilite["nombre_versions"],
            "nombre_fichiers": eligibilite["nombre_fichiers"],
            "nombre_fichiers_absents": len({item["chemin"] for item in fichiers_absents}),
            "fichiers_absents": fichiers_absents,
            "taille_totale_octets": eligibilite["taille_totale_octets"],
            "nombre_relations_juridiques": len(relations_auditees),
            "relations_juridiques": relations_auditees,
        }

        nouvelle_valeur = {
            "statut": "SUPPRESSION_DEFINITIVE",
            "motif": motif,
            "resultat_moteur": resultat_sql,
            "notifications_creees": len(notifications),
            "nombre_relations_juridiques_supprimees": len(relations_auditees),
        }

        evenement = journaliser(
            AuditLog.Action.SUPPRESSION_DEFINITIVE,
            utilisateur=acteur,
            objet_type="ged.document",
            objet_id=str(public_id),
            request=request,
            ancienne_valeur=ancienne_valeur,
            nouvelle_valeur=nouvelle_valeur,
        )

        return {
            "document_public_id": str(public_id),
            "nombre_versions": resultat_sql["nombre_versions"],
            "nombre_fichiers_en_attente": resultat_sql[
                "nombre_fichiers_en_attente"
            ],
            "nombre_relations_juridiques_supprimees": resultat_sql[
                "nombre_relations_supprimees"
            ],
            "nombre_publications_detachees": resultat_sql[
                "nombre_publications_detachees"
            ],
            "nombre_historiques_detaches": resultat_sql[
                "nombre_historiques_detaches"
            ],
            "nombre_workflows_detaches": resultat_sql[
                "nombre_workflows_detaches"
            ],
            "nombre_notifications_neutralisees": resultat_sql[
                "nombre_notifications_neutralisees"
            ],
            "notifications_creees": len(notifications),
            "audit_rang": evenement.rang,
            "motif": motif,
        }