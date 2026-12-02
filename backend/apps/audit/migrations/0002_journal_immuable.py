from django.db import migrations

CREER = """
-- Calcul du hachage d'une ligne (SHA-256 de ses champs et du hachage précédent)
CREATE OR REPLACE FUNCTION audit_calculer_hash(
    p_prev text, p_rang bigint, p_horodatage timestamptz, p_utilisateur bigint,
    p_username text, p_action text, p_objet_type text, p_objet_id text, p_ip inet,
    p_agent text, p_resultat text, p_ancienne jsonb, p_nouvelle jsonb
) RETURNS text AS $$
    SELECT encode(
        sha256(convert_to(
            concat_ws('|',
                COALESCE(p_prev, ''),
                p_rang::text,
                to_char(p_horodatage AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US'),
                COALESCE(p_utilisateur::text, ''),
                COALESCE(p_username, ''),
                COALESCE(p_action, ''),
                COALESCE(p_objet_type, ''),
                COALESCE(p_objet_id, ''),
                COALESCE(host(p_ip), ''),
                COALESCE(p_agent, ''),
                COALESCE(p_resultat, ''),
                COALESCE(p_ancienne::text, ''),
                COALESCE(p_nouvelle::text, '')
            ), 'UTF8')),
        'hex');
$$ LANGUAGE sql STABLE;

-- À l'insertion : rang, hachage précédent et hachage courant sont imposés par le serveur
CREATE OR REPLACE FUNCTION audit_auditlog_chainage() RETURNS trigger AS $$
DECLARE
    v_prev text;
    v_rang bigint;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('jdoc_audit_chainage'));
    SELECT a.rang, a.hash_courant INTO v_rang, v_prev
      FROM audit_auditlog a ORDER BY a.rang DESC LIMIT 1;
    NEW.rang := COALESCE(v_rang, 0) + 1;
    NEW.hash_precedent := COALESCE(v_prev, '');
    NEW.hash_courant := audit_calculer_hash(
        NEW.hash_precedent, NEW.rang, NEW.horodatage, NEW.utilisateur_id,
        NEW.username_snapshot, NEW.action, NEW.objet_type, NEW.objet_id, NEW.ip,
        NEW.user_agent, NEW.resultat, NEW.ancienne_valeur, NEW.nouvelle_valeur);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_auditlog_chainage
BEFORE INSERT ON audit_auditlog
FOR EACH ROW EXECUTE FUNCTION audit_auditlog_chainage();

-- Aucune modification ni suppression, ligne par ligne ou par TRUNCATE
CREATE OR REPLACE FUNCTION audit_auditlog_immuable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Le journal d''audit est en ajout seul (operation % refusee).', TG_OP
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_auditlog_immuable
BEFORE UPDATE OR DELETE ON audit_auditlog
FOR EACH ROW EXECUTE FUNCTION audit_auditlog_immuable();

CREATE TRIGGER audit_auditlog_non_vidable
BEFORE TRUNCATE ON audit_auditlog
FOR EACH STATEMENT EXECUTE FUNCTION audit_auditlog_immuable();

-- Contrôle d'intégrité : renvoie une ligne par anomalie (aucune ligne = journal intact)
CREATE OR REPLACE FUNCTION audit_verifier_chaine()
RETURNS TABLE (rang_ligne bigint, probleme text) AS $$
DECLARE
    r record;
    v_prev text := '';
    v_rang_prec bigint := 0;
    v_attendu text;
BEGIN
    FOR r IN SELECT * FROM audit_auditlog ORDER BY audit_auditlog.rang LOOP
        IF r.rang <> v_rang_prec + 1 THEN
            rang_ligne := r.rang; probleme := 'ligne manquante avant ce rang';
            RETURN NEXT;
        END IF;
        IF r.hash_precedent IS DISTINCT FROM v_prev THEN
            rang_ligne := r.rang; probleme := 'chainage rompu';
            RETURN NEXT;
        END IF;
        v_attendu := audit_calculer_hash(
            r.hash_precedent, r.rang, r.horodatage, r.utilisateur_id, r.username_snapshot,
            r.action, r.objet_type, r.objet_id, r.ip, r.user_agent, r.resultat,
            r.ancienne_valeur, r.nouvelle_valeur);
        IF r.hash_courant IS DISTINCT FROM v_attendu THEN
            rang_ligne := r.rang; probleme := 'contenu modifie';
            RETURN NEXT;
        END IF;
        v_prev := r.hash_courant;
        v_rang_prec := r.rang;
    END LOOP;
END;
$$ LANGUAGE plpgsql STABLE;

-- Le compte applicatif ne peut qu'ajouter et lire
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'jdoc_app') THEN
        REVOKE UPDATE, DELETE, TRUNCATE ON audit_auditlog FROM jdoc_app;
    END IF;
END
$$;
"""

SUPPRIMER = """
DROP FUNCTION IF EXISTS audit_verifier_chaine();
DROP TRIGGER IF EXISTS audit_auditlog_non_vidable ON audit_auditlog;
DROP TRIGGER IF EXISTS audit_auditlog_immuable ON audit_auditlog;
DROP TRIGGER IF EXISTS audit_auditlog_chainage ON audit_auditlog;
DROP FUNCTION IF EXISTS audit_auditlog_immuable();
DROP FUNCTION IF EXISTS audit_auditlog_chainage();
DROP FUNCTION IF EXISTS audit_calculer_hash(
    text, bigint, timestamptz, bigint, text, text, text, text, inet, text, text, jsonb, jsonb);
"""


def appliquer(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(CREER, params=None)


def annuler(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(SUPPRIMER, params=None)


class Migration(migrations.Migration):
    dependencies = [
        ("audit", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(appliquer, annuler),
    ]
