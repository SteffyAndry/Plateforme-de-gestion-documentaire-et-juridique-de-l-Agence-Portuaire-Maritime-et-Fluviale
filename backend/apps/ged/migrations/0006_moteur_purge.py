from django.db import migrations


GARDE_OWNER = """
DO $guard$
BEGIN
    IF current_user IS DISTINCT FROM 'jdoc_owner' THEN
        RAISE EXCEPTION
            'Purge executor migration requires jdoc_owner.';
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM jdoc_private.purge_secret
        WHERE id = 1
          AND octet_length(secret) = 32
    ) THEN
        RAISE EXCEPTION
            'The private purge HMAC secret is missing or invalid.';
    END IF;
END;
$guard$;
"""


CREER = r"""
CREATE OR REPLACE FUNCTION public.ged_purger_document(
    p_document_id bigint,
    p_document_public_id uuid,
    p_actor_id bigint,
    p_nonce uuid,
    p_signature text,
    p_motif text
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, jdoc_private
AS $function$
DECLARE
    v_transaction_id bigint;
    v_message text;
    v_secret bytea;
    v_signature_attendue text;

    v_document record;
    v_texte_id bigint;
    v_regle_active boolean;
    v_regle_sort_final text;

    v_nombre_versions integer;
    v_nombre_fichiers integer;
    v_publications integer;
    v_historiques integer;
    v_workflows integer;
    v_droits integer;
    v_mots_cles integer;
    v_notifications integer;

BEGIN
    -- --------------------------------------------------------
    -- 1. VALIDATION DES PARAMETRES
    -- --------------------------------------------------------

    IF p_document_id IS NULL OR p_document_id <= 0
       OR p_actor_id IS NULL OR p_actor_id <= 0
       OR p_document_public_id IS NULL
       OR p_nonce IS NULL THEN
        RAISE EXCEPTION
            'Parametres de purge incomplets.'
            USING ERRCODE = 'invalid_parameter_value';
    END IF;

    IF p_motif IS NULL
       OR btrim(p_motif) = ''
       OR length(btrim(p_motif)) > 2000 THEN
        RAISE EXCEPTION
            'Le motif de purge est obligatoire et limite a 2000 caracteres.'
            USING ERRCODE = 'invalid_parameter_value';
    END IF;

    IF p_signature IS NULL
       OR p_signature !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION
            'Signature HMAC absente ou mal formee.'
            USING ERRCODE = 'invalid_authorization_specification';
    END IF;


    -- Verrou global avant les verrous de lignes.
    -- Il empêche le partage concurrent d'un chemin de fichier.
    LOCK TABLE public.ged_version IN SHARE ROW EXCLUSIVE MODE;

    -- --------------------------------------------------------
    -- 2. VERIFICATION DU DOCUMENT ET VERROUILLAGE
    -- --------------------------------------------------------

    SELECT
        d.*,
        r.actif AS regle_active,
        r.sort_final AS regle_sort_final
      INTO v_document
      FROM public.ged_document d
      LEFT JOIN public.ref_regle_conservation r
        ON r.id = d.regle_conservation_id
     WHERE d.id = p_document_id
     FOR UPDATE OF d;

    IF NOT FOUND THEN
        RAISE EXCEPTION
            'Document introuvable.'
            USING ERRCODE = 'no_data_found';
    END IF;

    IF v_document.public_id IS DISTINCT FROM p_document_public_id THEN
        RAISE EXCEPTION
            'Identifiant public du document incoherent.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    IF v_document.est_juridique IS DISTINCT FROM TRUE THEN
        RAISE EXCEPTION
            'Seuls les documents juridiques peuvent etre purges.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;


    -- Verrouille les versions, publications et workflows existants.
    -- Le verrou du document bloque aussi les nouvelles references FK.
    PERFORM 1
      FROM public.ged_version v
     WHERE v.document_id = p_document_id
     ORDER BY v.id
     FOR UPDATE;

    PERFORM 1
      FROM public.publication_publication p
     WHERE p.document_id = p_document_id
     ORDER BY p.id
     FOR UPDATE;

    PERFORM 1
      FROM public.workflow_workflowinstance wi
     WHERE wi.document_id = p_document_id
     ORDER BY wi.id
     FOR UPDATE;

    -- --------------------------------------------------------
    -- 3. ROLE JURIDIQUE VERIFIE DIRECTEMENT EN BASE
    -- --------------------------------------------------------

    IF NOT EXISTS (
        SELECT 1
        FROM public.accounts_utilisateur u
        JOIN public.accounts_utilisateur_groups ug
          ON ug.utilisateur_id = u.id
        JOIN public.auth_group g
          ON g.id = ug.group_id
        WHERE u.id = p_actor_id
          AND u.is_active = TRUE
          AND (
              u.date_expiration IS NULL
              OR u.date_expiration > clock_timestamp()
          )
          AND g.name = 'ROLE_RESPONSABLE_JURIDIQUE'
    ) THEN
        RAISE EXCEPTION
            'Acteur refuse : ROLE_RESPONSABLE_JURIDIQUE requis.'
            USING ERRCODE = 'insufficient_privilege';
    END IF;


    -- Verrouille la règle et relit ses valeurs courantes.
    -- FOR SHARE empêche une modification concurrente pendant la purge.
    SELECT r.actif, r.sort_final
      INTO v_regle_active, v_regle_sort_final
      FROM public.ref_regle_conservation r
     WHERE r.id = v_document.regle_conservation_id
     FOR SHARE;

    IF NOT FOUND THEN
        RAISE EXCEPTION
            'Regle de conservation absente ou introuvable.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    -- --------------------------------------------------------
    -- 4. REGLE DE CONSERVATION ET ECHEANCE LOCALE
    -- --------------------------------------------------------

    IF v_document.regle_conservation_id IS NULL
       OR v_regle_active IS DISTINCT FROM TRUE
       OR v_regle_sort_final IS DISTINCT FROM 'DESTRUCTION' THEN
        RAISE EXCEPTION
            'La regle de conservation ne permet pas la destruction.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    IF v_document.conservation_jusqua IS NULL THEN
        RAISE EXCEPTION
            'Date explicite de fin de conservation absente.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    IF v_document.conservation_jusqua >
        (clock_timestamp() AT TIME ZONE 'Indian/Antananarivo')::date THEN
        RAISE EXCEPTION
            'La periode de conservation n''est pas terminee.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;


    -- --------------------------------------------------------
    -- 5. PUBLICATIONS ACTIVES OU SUSPENDUES
    -- --------------------------------------------------------

    IF EXISTS (
        SELECT 1
        FROM public.publication_publication p
        WHERE p.document_id = p_document_id
          AND p.etat IS DISTINCT FROM 'RETIRE'
    ) THEN
        RAISE EXCEPTION
            'Une publication est encore active ou suspendue.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;


    -- --------------------------------------------------------
    -- 6. FICHE JURIDIQUE ET RELATIONS
    -- --------------------------------------------------------

    SELECT t.id
      INTO v_texte_id
      FROM public.juridique_textejuridique t
     WHERE t.document_id = p_document_id
     FOR UPDATE;

    IF v_texte_id IS NULL THEN
        RAISE EXCEPTION
            'La fiche juridique du document est absente.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    -- Verrouille les historiques avant leur detachement.
    PERFORM 1
      FROM public.juridique_statuthistorique h
     WHERE h.texte_id = v_texte_id
     ORDER BY h.id
     FOR UPDATE;

    IF EXISTS (
        SELECT 1
        FROM public.juridique_relationjuridique r
        WHERE r.texte_source_id = v_texte_id
           OR r.texte_cible_id = v_texte_id
    ) THEN
        RAISE EXCEPTION
            'Le texte possede encore des relations juridiques.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;


    -- --------------------------------------------------------
    -- 7. VERIFICATION DES VERSIONS ET DES FICHIERS
    -- --------------------------------------------------------

    SELECT COUNT(*)
      INTO v_nombre_versions
      FROM public.ged_version v
     WHERE v.document_id = p_document_id;

    IF v_nombre_versions = 0 THEN
        RAISE EXCEPTION
            'Aucune version a archiver dans la file de purge.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM public.ged_version v
        WHERE v.document_id = p_document_id
          AND (
              btrim(COALESCE(v.fichier_chemin, '')) = ''
              OR lower(v.sha256) !~ '^[0-9a-f]{64}$'
          )
    ) THEN
        RAISE EXCEPTION
            'Chemin ou empreinte SHA-256 invalide.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM public.ged_version v
        WHERE v.document_id = p_document_id
        GROUP BY v.fichier_chemin
        HAVING COUNT(DISTINCT lower(v.sha256)) > 1
    ) THEN
        RAISE EXCEPTION
            'Un chemin de fichier possede plusieurs empreintes.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM public.ged_version cible
        JOIN public.ged_version autre
          ON autre.fichier_chemin = cible.fichier_chemin
         AND autre.document_id <> p_document_id
        WHERE cible.document_id = p_document_id
    ) THEN
        RAISE EXCEPTION
            'Un fichier est partage avec un autre document.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM public.ged_version v
        JOIN public.ged_fichier_purge_attente q
          ON q.chemin = v.fichier_chemin
        WHERE v.document_id = p_document_id
    ) THEN
        RAISE EXCEPTION
            'Un fichier est deja programme pour la purge.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    SELECT COUNT(DISTINCT v.fichier_chemin)
      INTO v_nombre_fichiers
      FROM public.ged_version v
     WHERE v.document_id = p_document_id;


    -- --------------------------------------------------------
    -- 8. VALIDATION HMAC LIEE A CETTE TRANSACTION
    -- --------------------------------------------------------

    v_transaction_id := txid_current();

    SELECT s.secret
      INTO v_secret
      FROM jdoc_private.purge_secret s
     WHERE s.id = 1;

    IF v_secret IS NULL OR octet_length(v_secret) <> 32 THEN
        RAISE EXCEPTION
            'Cle HMAC privee indisponible.'
            USING ERRCODE = 'invalid_authorization_specification';
    END IF;

    v_message :=
        'JDOC-PURGE-DOCUMENT-V1'
        || '|' || v_transaction_id::text
        || '|' || p_document_id::text
        || '|' || p_document_public_id::text
        || '|' || p_actor_id::text
        || '|' || p_nonce::text;

    v_signature_attendue := encode(
        public.hmac(
            convert_to(v_message, 'UTF8'),
            v_secret,
            'sha256'
        ),
        'hex'
    );

    IF v_signature_attendue IS DISTINCT FROM p_signature THEN
        RAISE EXCEPTION
            'Signature HMAC invalide ou autorisation rejouee.'
            USING ERRCODE = 'invalid_authorization_specification';
    END IF;


    -- --------------------------------------------------------
    -- 9. CONTEXTE PRIVE TEMPORAIRE
    -- --------------------------------------------------------

    INSERT INTO jdoc_private.purge_context (
        backend_pid,
        transaction_id,
        document_id,
        actor_id,
        nonce
    )
    VALUES (
        pg_backend_pid(),
        v_transaction_id,
        p_document_id,
        p_actor_id,
        p_nonce
    );


    -- --------------------------------------------------------
    -- 10. MISE EN FILE DES FICHIERS (AUCUN EFFACEMENT PHYSIQUE)
    -- --------------------------------------------------------

    INSERT INTO public.ged_fichier_purge_attente (
        document_public_id,
        chemin,
        sha256,
        tentatives,
        derniere_erreur,
        cree_le,
        dernier_essai
    )
    SELECT
        p_document_public_id,
        v.fichier_chemin,
        MIN(lower(v.sha256)),
        0,
        '',
        clock_timestamp(),
        NULL
    FROM public.ged_version v
    WHERE v.document_id = p_document_id
    GROUP BY v.fichier_chemin;

    -- La contrainte UNIQUE sur chemin protège les doublons.


    -- --------------------------------------------------------
    -- 11. DETACHEMENT DES ARCHIVES
    -- --------------------------------------------------------

    UPDATE public.publication_publication
       SET document_id = NULL,
           version_id = NULL
     WHERE document_id = p_document_id;

    GET DIAGNOSTICS v_publications = ROW_COUNT;


    IF v_texte_id IS NOT NULL THEN
        UPDATE public.juridique_statuthistorique
           SET texte_id = NULL
         WHERE texte_id = v_texte_id;

        GET DIAGNOSTICS v_historiques = ROW_COUNT;
    ELSE
        v_historiques := 0;
    END IF;


    UPDATE public.workflow_workflowinstance
       SET document_id = NULL
     WHERE document_id = p_document_id;

    GET DIAGNOSTICS v_workflows = ROW_COUNT;


    -- --------------------------------------------------------
    -- 12. NEUTRALISATION DES LIENS DE NOTIFICATION
    -- --------------------------------------------------------

    UPDATE public.notifications_notification
       SET objet_type = '',
           objet_id = ''
     WHERE objet_type = 'ged.document'
       AND objet_id = p_document_public_id::text;

    GET DIAGNOSTICS v_notifications = ROW_COUNT;


    -- --------------------------------------------------------
    -- 13. SUPPRESSION DES DROITS ET ASSOCIATIONS GED
    -- --------------------------------------------------------

    DELETE FROM public.ged_droitacces
     WHERE document_id = p_document_id;

    GET DIAGNOSTICS v_droits = ROW_COUNT;


    DELETE FROM public.ged_document_mots_cles
     WHERE document_id = p_document_id;

    GET DIAGNOSTICS v_mots_cles = ROW_COUNT;


    -- La référence circulaire Document -> Version doit être levée.
    UPDATE public.ged_document
       SET version_courante_id = NULL
     WHERE id = p_document_id;


    -- --------------------------------------------------------
    -- 14. SUPPRESSION DES DONNEES DERIVEES DES VERSIONS
    -- --------------------------------------------------------

    DELETE FROM public.indexation_contenuindexe ci
    USING public.ged_version v
    WHERE ci.version_id = v.id
      AND v.document_id = p_document_id;

    DELETE FROM public.indexation_traitementfichier tf
    USING public.ged_version v
    WHERE tf.version_id = v.id
      AND v.document_id = p_document_id;


    -- --------------------------------------------------------
    -- 15. SUPPRESSION DE LA FICHE JURIDIQUE
    -- --------------------------------------------------------

    IF v_texte_id IS NOT NULL THEN
        DELETE FROM public.juridique_textejuridique
         WHERE id = v_texte_id;
    END IF;


    -- --------------------------------------------------------
    -- 16. SUPPRESSION DES VERSIONS SOUS CONTEXTE
    -- --------------------------------------------------------

    DELETE FROM public.ged_version
     WHERE document_id = p_document_id;


    -- --------------------------------------------------------
    -- 17. SUPPRESSION DU DOCUMENT SOUS CONTEXTE
    -- --------------------------------------------------------

    DELETE FROM public.ged_document
     WHERE id = p_document_id;


    -- --------------------------------------------------------
    -- 18. SUPPRESSION DU CONTEXTE PRIVILEGIE
    -- --------------------------------------------------------

    DELETE FROM jdoc_private.purge_context
     WHERE backend_pid = pg_backend_pid()
       AND transaction_id = v_transaction_id
       AND document_id = p_document_id;


    -- --------------------------------------------------------
    -- 19. COMPTE RENDU
    -- --------------------------------------------------------

    RETURN jsonb_build_object(
        'document_public_id', p_document_public_id::text,
        'nombre_versions', v_nombre_versions,
        'nombre_fichiers_en_attente', v_nombre_fichiers,
        'nombre_publications_detachees', v_publications,
        'nombre_historiques_detaches', v_historiques,
        'nombre_workflows_detaches', v_workflows,
        'nombre_droits_supprimes', v_droits,
        'nombre_associations_mots_cles_supprimees', v_mots_cles,
        'nombre_notifications_neutralisees', v_notifications,
        'motif', btrim(p_motif)
    );
END;
$function$;

REVOKE ALL ON FUNCTION public.ged_purger_document(
    bigint, uuid, bigint, uuid, text, text
) FROM PUBLIC;

REVOKE ALL ON FUNCTION public.ged_purger_document(
    bigint, uuid, bigint, uuid, text, text
) FROM jdoc_owner;

GRANT EXECUTE ON FUNCTION public.ged_purger_document(
    bigint, uuid, bigint, uuid, text, text
) TO jdoc_app;

COMMENT ON FUNCTION public.ged_purger_document(
    bigint, uuid, bigint, uuid, text, text
) IS
'Transactional definitive GED purge. Requires a transaction-bound HMAC authorization generated by the trusted Django process.';


-- Fonction de verrouillage préalable appelée par le service Django.
-- Le verrou est détenu jusqu'à la fin de la transaction appelante.
CREATE OR REPLACE FUNCTION public.ged_verrouiller_purge_versions()
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $lock$
BEGIN
    LOCK TABLE public.ged_version IN SHARE ROW EXCLUSIVE MODE;
END;
$lock$;

REVOKE ALL ON FUNCTION public.ged_verrouiller_purge_versions() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.ged_verrouiller_purge_versions() TO jdoc_app;

COMMENT ON FUNCTION public.ged_verrouiller_purge_versions() IS
'Acquires a transaction-scoped lock on GED versions before physical file validation.';
"""


class Migration(migrations.Migration):

    dependencies = [
        ("ged", "0005_purge_guardrails"),
    ]

    operations = [
        migrations.RunSQL(
            sql=GARDE_OWNER + CREER,
            reverse_sql=None,
        ),
    ]