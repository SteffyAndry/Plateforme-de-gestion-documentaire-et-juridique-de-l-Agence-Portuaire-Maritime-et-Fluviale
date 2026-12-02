from django.db import migrations


GARDE_OWNER = """
DO $guard$
BEGIN
    IF current_user IS DISTINCT FROM 'jdoc_owner' THEN
        RAISE EXCEPTION
            'Purge guardrails migration requires jdoc_owner.';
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

    IF NOT EXISTS (
        SELECT 1 FROM pg_roles WHERE rolname = 'jdoc_app'
    ) THEN
        RAISE EXCEPTION
            'Database role jdoc_app does not exist.';
    END IF;
END;
$guard$;
"""


CREER = r"""
-- ============================================================
-- 1. CONTEXTE PRIVE, LIE AU PID ET A LA TRANSACTION
-- ============================================================

CREATE TABLE jdoc_private.purge_context (
    backend_pid integer NOT NULL,
    transaction_id bigint NOT NULL,
    document_id bigint NOT NULL,
    actor_id bigint NOT NULL,
    nonce uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (backend_pid, transaction_id, document_id)
);

REVOKE ALL ON TABLE jdoc_private.purge_context FROM PUBLIC;
REVOKE ALL ON TABLE jdoc_private.purge_context FROM jdoc_app;

COMMENT ON TABLE jdoc_private.purge_context IS
'Authorization context created only by the signed SECURITY DEFINER purge executor.';


-- ============================================================
-- 2. VERIFICATION DU CONTEXTE ET DU ROLE JURIDIQUE
-- ============================================================

CREATE OR REPLACE FUNCTION jdoc_private.purge_autorise(
    p_document_id bigint
)
RETURNS boolean
LANGUAGE sql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, public, jdoc_private
AS $function$
    SELECT EXISTS (
        SELECT 1
        FROM jdoc_private.purge_context pc
        JOIN public.accounts_utilisateur u
          ON u.id = pc.actor_id
        JOIN public.accounts_utilisateur_groups ug
          ON ug.utilisateur_id = u.id
        JOIN public.auth_group g
          ON g.id = ug.group_id
        WHERE pc.backend_pid = pg_catalog.pg_backend_pid()
          AND pc.transaction_id = pg_catalog.txid_current()
          AND pc.document_id = p_document_id
          AND u.is_active = TRUE
          AND (
              u.date_expiration IS NULL
              OR u.date_expiration > pg_catalog.clock_timestamp()
          )
          AND g.name = 'ROLE_RESPONSABLE_JURIDIQUE'
    );
$function$;

REVOKE ALL ON FUNCTION jdoc_private.purge_autorise(bigint) FROM PUBLIC;
REVOKE ALL ON FUNCTION jdoc_private.purge_autorise(bigint) FROM jdoc_app;


-- ============================================================
-- 3. VERSION VALIDEE : PROTECTION CONSERVEE
-- ============================================================

CREATE OR REPLACE FUNCTION public.ged_version_validee_immuable()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, jdoc_private
AS $function$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF NOT jdoc_private.purge_autorise(OLD.document_id) THEN
            RAISE EXCEPTION
                'La suppression de la version % du document % exige une purge autorisee.',
                OLD.numero, OLD.document_id
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        RETURN OLD;
    END IF;

    IF OLD.statut = 'VALIDEE' THEN
        RAISE EXCEPTION
            'La version % (document %) est validee : modification interdite.',
            OLD.numero, OLD.document_id
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    RETURN NEW;
END;
$function$;

REVOKE ALL ON FUNCTION public.ged_version_validee_immuable() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.ged_version_validee_immuable() TO jdoc_app;


-- ============================================================
-- 4. DOCUMENT : PAS DE SUPPRESSION DIRECTE
-- ============================================================

CREATE OR REPLACE FUNCTION public.ged_document_purge_protege()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, jdoc_private
AS $function$
BEGIN
    IF NOT jdoc_private.purge_autorise(OLD.id) THEN
        RAISE EXCEPTION
            'Suppression du document % refusee : autorisation de purge absente.',
            OLD.id
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    RETURN OLD;
END;
$function$;

CREATE TRIGGER ged_document_purge_protege
BEFORE DELETE ON public.ged_document
FOR EACH ROW
EXECUTE FUNCTION public.ged_document_purge_protege();

REVOKE ALL ON FUNCTION public.ged_document_purge_protege() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.ged_document_purge_protege() TO jdoc_app;


-- ============================================================
-- 5. FICHE JURIDIQUE : SUPPRESSION SOUS CONTEXTE UNIQUEMENT
-- ============================================================

CREATE OR REPLACE FUNCTION public.juridique_texte_purge_protege()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, jdoc_private
AS $function$
BEGIN
    IF NOT jdoc_private.purge_autorise(OLD.document_id) THEN
        RAISE EXCEPTION
            'Suppression de la fiche juridique % refusee hors purge autorisee.',
            OLD.id
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    RETURN OLD;
END;
$function$;

CREATE TRIGGER juridique_texte_purge_protege
BEFORE DELETE ON public.juridique_textejuridique
FOR EACH ROW
EXECUTE FUNCTION public.juridique_texte_purge_protege();

REVOKE ALL ON FUNCTION public.juridique_texte_purge_protege() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.juridique_texte_purge_protege() TO jdoc_app;


-- ============================================================
-- 6. PUBLICATIONS : INSTANTANES ET DETACHEMENT CONTROLE
-- ============================================================

CREATE OR REPLACE FUNCTION public.publication_purge_garde()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, jdoc_private
AS $function$
DECLARE
    v_doc record;
    v_version record;
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.document_id IS NULL OR NEW.version_id IS NULL THEN
            RAISE EXCEPTION
                'Une nouvelle publication doit etre liee a un document et une version.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        SELECT d.public_id, d.titre, d.reference
          INTO v_doc
          FROM public.ged_document d
         WHERE d.id = NEW.document_id;

        IF NOT FOUND THEN
            RAISE EXCEPTION
                'Document de publication introuvable.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        SELECT
            v.document_id,
            v.numero,
            v.nom_original,
            v.mime,
            v.sha256,
            v.taille_octets
          INTO v_version
          FROM public.ged_version v
         WHERE v.id = NEW.version_id;

        IF NOT FOUND
           OR v_version.document_id IS DISTINCT FROM NEW.document_id THEN
            RAISE EXCEPTION
                'La version de publication doit appartenir au document.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        NEW.document_public_id_snapshot := v_doc.public_id;
        NEW.document_titre_snapshot := v_doc.titre;
        NEW.document_reference_snapshot := v_doc.reference;
        NEW.version_numero_snapshot := v_version.numero;
        NEW.version_nom_original_snapshot := v_version.nom_original;
        NEW.version_mime_snapshot := v_version.mime;
        NEW.version_sha256_snapshot := v_version.sha256;
        NEW.version_taille_octets_snapshot := v_version.taille_octets;

        RETURN NEW;
    END IF;

    -- Une publication deja detachee est un enregistrement d'archive immuable.
    IF OLD.document_id IS NULL OR OLD.version_id IS NULL THEN
        IF NEW IS DISTINCT FROM OLD THEN
            RAISE EXCEPTION
                'Une publication detachee est immuable.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        RETURN NEW;
    END IF;

    IF NEW.document_id IS DISTINCT FROM OLD.document_id
       OR NEW.version_id IS DISTINCT FROM OLD.version_id THEN

        IF OLD.document_id IS NULL
           OR OLD.version_id IS NULL
           OR OLD.etat IS DISTINCT FROM 'RETIRE'
           OR NEW.etat IS DISTINCT FROM OLD.etat
           OR NEW.document_id IS NOT NULL
           OR NEW.version_id IS NOT NULL
           OR NOT jdoc_private.purge_autorise(OLD.document_id) THEN
            RAISE EXCEPTION
                'Detachement de publication refuse : purge autorisee et etat RETIRE obligatoires.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        SELECT d.public_id, d.titre, d.reference
          INTO v_doc
          FROM public.ged_document d
         WHERE d.id = OLD.document_id;

        IF NOT FOUND THEN
            RAISE EXCEPTION
                'Document source de la publication introuvable.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        SELECT
            v.document_id,
            v.numero,
            v.nom_original,
            v.mime,
            v.sha256,
            v.taille_octets
          INTO v_version
          FROM public.ged_version v
         WHERE v.id = OLD.version_id;

        IF NOT FOUND
           OR v_version.document_id IS DISTINCT FROM OLD.document_id THEN
            RAISE EXCEPTION
                'Version source de la publication incoherente.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        IF NEW.document_public_id_snapshot IS DISTINCT FROM v_doc.public_id
           OR NEW.document_titre_snapshot IS DISTINCT FROM v_doc.titre
           OR NEW.document_reference_snapshot IS DISTINCT FROM v_doc.reference
           OR NEW.version_numero_snapshot IS DISTINCT FROM v_version.numero
           OR NEW.version_nom_original_snapshot IS DISTINCT FROM v_version.nom_original
           OR NEW.version_mime_snapshot IS DISTINCT FROM v_version.mime
           OR NEW.version_sha256_snapshot IS DISTINCT FROM v_version.sha256
           OR NEW.version_taille_octets_snapshot IS DISTINCT FROM v_version.taille_octets THEN
            RAISE EXCEPTION
                'Les instantanes de publication ne correspondent pas aux donnees sources.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        IF ROW(
            NEW.etat,
            NEW.publie_par_id,
            NEW.date_publication,
            NEW.retire_par_id,
            NEW.date_retrait,
            NEW.motif_retrait,
            NEW.created_at
        ) IS DISTINCT FROM ROW(
            OLD.etat,
            OLD.publie_par_id,
            OLD.date_publication,
            OLD.retire_par_id,
            OLD.date_retrait,
            OLD.motif_retrait,
            OLD.created_at
        ) THEN
            RAISE EXCEPTION
                'Le detachement ne peut modifier les autres donnees de publication.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        RETURN NEW;
    END IF;

    IF ROW(
        NEW.document_public_id_snapshot,
        NEW.document_titre_snapshot,
        NEW.document_reference_snapshot,
        NEW.version_numero_snapshot,
        NEW.version_nom_original_snapshot,
        NEW.version_mime_snapshot,
        NEW.version_sha256_snapshot,
        NEW.version_taille_octets_snapshot
    ) IS DISTINCT FROM ROW(
        OLD.document_public_id_snapshot,
        OLD.document_titre_snapshot,
        OLD.document_reference_snapshot,
        OLD.version_numero_snapshot,
        OLD.version_nom_original_snapshot,
        OLD.version_mime_snapshot,
        OLD.version_sha256_snapshot,
        OLD.version_taille_octets_snapshot
    ) THEN

        IF ROW(
            NEW.document_public_id_snapshot,
            NEW.document_titre_snapshot,
            NEW.document_reference_snapshot,
            NEW.version_numero_snapshot,
            NEW.version_nom_original_snapshot,
            NEW.version_mime_snapshot,
            NEW.version_sha256_snapshot,
            NEW.version_taille_octets_snapshot
        ) IS NULL THEN
            NEW.document_public_id_snapshot := OLD.document_public_id_snapshot;
            NEW.document_titre_snapshot := OLD.document_titre_snapshot;
            NEW.document_reference_snapshot := OLD.document_reference_snapshot;
            NEW.version_numero_snapshot := OLD.version_numero_snapshot;
            NEW.version_nom_original_snapshot := OLD.version_nom_original_snapshot;
            NEW.version_mime_snapshot := OLD.version_mime_snapshot;
            NEW.version_sha256_snapshot := OLD.version_sha256_snapshot;
            NEW.version_taille_octets_snapshot := OLD.version_taille_octets_snapshot;
        ELSE
            RAISE EXCEPTION
                'Les instantanes de publication sont proteges contre les modifications directes.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
    END IF;

    RETURN NEW;
END;
$function$;

CREATE TRIGGER publication_purge_garde
BEFORE INSERT OR UPDATE ON public.publication_publication
FOR EACH ROW
EXECUTE FUNCTION public.publication_purge_garde();

REVOKE ALL ON FUNCTION public.publication_purge_garde() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.publication_purge_garde() TO jdoc_app;


-- ============================================================
-- 7. HISTORIQUES DE STATUT : CONSERVATION ET DETACHEMENT
-- ============================================================

CREATE OR REPLACE FUNCTION public.juridique_statuthistorique_purge_garde()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, jdoc_private
AS $function$
DECLARE
    v_texte record;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION
            'Un historique de statut ne peut pas etre supprime.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF NEW.texte_id IS NULL THEN
            RAISE EXCEPTION
                'Un nouvel historique doit etre lie a un texte juridique.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        SELECT
            t.document_id,
            t.public_id,
            t.numero,
            t.titre_officiel,
            t.date_texte
          INTO v_texte
          FROM public.juridique_textejuridique t
         WHERE t.id = NEW.texte_id;

        IF NOT FOUND THEN
            RAISE EXCEPTION
                'Texte juridique de l''historique introuvable.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        NEW.texte_public_id_snapshot := v_texte.public_id;
        NEW.texte_numero_snapshot := v_texte.numero;
        NEW.texte_titre_snapshot := v_texte.titre_officiel;
        NEW.texte_date_snapshot := v_texte.date_texte;

        RETURN NEW;
    END IF;

    -- Un historique deja detache ne peut plus etre modifie.
    IF OLD.texte_id IS NULL THEN
        IF NEW IS DISTINCT FROM OLD THEN
            RAISE EXCEPTION
                'Un historique detache est immuable.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        RETURN NEW;
    END IF;

    IF NEW.texte_id IS DISTINCT FROM OLD.texte_id THEN
        IF OLD.texte_id IS NULL OR NEW.texte_id IS NOT NULL THEN
            RAISE EXCEPTION
                'Un historique ne peut etre que detache dans une purge autorisee.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        SELECT
            t.document_id,
            t.public_id,
            t.numero,
            t.titre_officiel,
            t.date_texte
          INTO v_texte
          FROM public.juridique_textejuridique t
         WHERE t.id = OLD.texte_id;

        IF NOT FOUND
           OR NOT jdoc_private.purge_autorise(v_texte.document_id) THEN
            RAISE EXCEPTION
                'Detachement de l''historique refuse hors purge autorisee.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        IF NEW.texte_public_id_snapshot IS DISTINCT FROM v_texte.public_id
           OR NEW.texte_numero_snapshot IS DISTINCT FROM v_texte.numero
           OR NEW.texte_titre_snapshot IS DISTINCT FROM v_texte.titre_officiel
           OR NEW.texte_date_snapshot IS DISTINCT FROM v_texte.date_texte THEN
            RAISE EXCEPTION
                'Les instantanes de l''historique sont incomplets ou incoherents.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        IF ROW(
            NEW.statut_id,
            NEW.date_effet_debut,
            NEW.date_effet_fin,
            NEW.propose_par_id,
            NEW.valide_par_id,
            NEW.date_validation,
            NEW.motif,
            NEW.created_at
        ) IS DISTINCT FROM ROW(
            OLD.statut_id,
            OLD.date_effet_debut,
            OLD.date_effet_fin,
            OLD.propose_par_id,
            OLD.valide_par_id,
            OLD.date_validation,
            OLD.motif,
            OLD.created_at
        ) THEN
            RAISE EXCEPTION
                'Le detachement ne peut modifier le contenu de l''historique.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        RETURN NEW;
    END IF;

    IF ROW(
        NEW.texte_public_id_snapshot,
        NEW.texte_numero_snapshot,
        NEW.texte_titre_snapshot,
        NEW.texte_date_snapshot
    ) IS DISTINCT FROM ROW(
        OLD.texte_public_id_snapshot,
        OLD.texte_numero_snapshot,
        OLD.texte_titre_snapshot,
        OLD.texte_date_snapshot
    ) THEN

        IF ROW(
            NEW.texte_public_id_snapshot,
            NEW.texte_numero_snapshot,
            NEW.texte_titre_snapshot,
            NEW.texte_date_snapshot
        ) IS NULL THEN
            NEW.texte_public_id_snapshot := OLD.texte_public_id_snapshot;
            NEW.texte_numero_snapshot := OLD.texte_numero_snapshot;
            NEW.texte_titre_snapshot := OLD.texte_titre_snapshot;
            NEW.texte_date_snapshot := OLD.texte_date_snapshot;
        ELSE
            RAISE EXCEPTION
                'Les instantanes de l''historique sont proteges.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
    END IF;

    RETURN NEW;
END;
$function$;

CREATE TRIGGER juridique_statuthistorique_purge_garde
BEFORE INSERT OR UPDATE OR DELETE ON public.juridique_statuthistorique
FOR EACH ROW
EXECUTE FUNCTION public.juridique_statuthistorique_purge_garde();

REVOKE ALL ON FUNCTION public.juridique_statuthistorique_purge_garde() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.juridique_statuthistorique_purge_garde() TO jdoc_app;


-- ============================================================
-- 8. WORKFLOW : DETACHEMENT, MAIS JAMAIS DE SUPPRESSION
-- ============================================================

-- Remplit les instantanes des instances de workflow deja existantes.
UPDATE public.workflow_workflowinstance wi
   SET document_public_id_snapshot = d.public_id
  FROM public.ged_document d
 WHERE wi.document_id = d.id
   AND wi.document_public_id_snapshot IS NULL;

CREATE OR REPLACE FUNCTION public.workflow_workflowinstance_purge_garde()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, jdoc_private
AS $function$
DECLARE
    v_public_id uuid;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION
            'Une instance de workflow doit etre conservee.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF NEW.document_id IS NULL THEN
            RAISE EXCEPTION
                'Une nouvelle instance de workflow doit etre liee a un document.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        SELECT d.public_id
          INTO v_public_id
          FROM public.ged_document d
         WHERE d.id = NEW.document_id;

        IF NOT FOUND THEN
            RAISE EXCEPTION
                'Document de workflow introuvable.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        NEW.document_public_id_snapshot := v_public_id;
        RETURN NEW;
    END IF;

    -- Une instance deja detachee conserve son historique sans modification.
    IF OLD.document_id IS NULL THEN
        IF NEW IS DISTINCT FROM OLD THEN
            RAISE EXCEPTION
                'Une instance de workflow detachee est immuable.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        RETURN NEW;
    END IF;

    IF NEW.document_id IS DISTINCT FROM OLD.document_id THEN
        IF OLD.document_id IS NULL
           OR NEW.document_id IS NOT NULL
           OR NOT jdoc_private.purge_autorise(OLD.document_id) THEN
            RAISE EXCEPTION
                'Detachement du workflow refuse hors purge autorisee.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        SELECT d.public_id
          INTO v_public_id
          FROM public.ged_document d
         WHERE d.id = OLD.document_id;

        IF NOT FOUND
           OR NEW.document_public_id_snapshot IS DISTINCT FROM v_public_id THEN
            RAISE EXCEPTION
                'Instantane d''identite du workflow invalide.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        IF ROW(
            NEW.definition,
            NEW.etat,
            NEW.cree_par_id,
            NEW.created_at,
            NEW.updated_at
        ) IS DISTINCT FROM ROW(
            OLD.definition,
            OLD.etat,
            OLD.cree_par_id,
            OLD.created_at,
            OLD.updated_at
        ) THEN
            RAISE EXCEPTION
                'Le detachement ne peut modifier les donnees du workflow.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;

        RETURN NEW;
    END IF;

    IF NEW.document_public_id_snapshot IS DISTINCT FROM OLD.document_public_id_snapshot THEN
        IF NEW.document_public_id_snapshot IS NULL THEN
            NEW.document_public_id_snapshot := OLD.document_public_id_snapshot;
        ELSE
            RAISE EXCEPTION
                'L''instantane du workflow est protege.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
    END IF;

    RETURN NEW;
END;
$function$;

CREATE TRIGGER workflow_workflowinstance_purge_garde
BEFORE INSERT OR UPDATE OR DELETE ON public.workflow_workflowinstance
FOR EACH ROW
EXECUTE FUNCTION public.workflow_workflowinstance_purge_garde();

REVOKE ALL ON FUNCTION public.workflow_workflowinstance_purge_garde() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.workflow_workflowinstance_purge_garde() TO jdoc_app;


-- ============================================================
-- 9. PRIVILEGES DES FONCTIONS DE PROTECTION
-- ============================================================

REVOKE ALL ON FUNCTION public.ged_document_purge_protege() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.juridique_texte_purge_protege() FROM PUBLIC;

"""


class Migration(migrations.Migration):

    dependencies = [
        ("ged", "0004_purge_hmac_store"),
        ("publication", "0003_snapshots_detachement"),
        ("juridique", "0003_snapshots_detachement"),
        ("workflow", "0003_workflow_document_detachable"),
    ]

    operations = [
        migrations.RunSQL(
            sql=GARDE_OWNER + CREER,
            reverse_sql=None,
        ),
    ]