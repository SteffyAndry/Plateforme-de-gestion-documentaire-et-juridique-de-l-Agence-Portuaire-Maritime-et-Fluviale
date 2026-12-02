from django.db import migrations

CREER = """
CREATE OR REPLACE FUNCTION publication_garde() RETURNS trigger AS $$
DECLARE
    v_doc_version bigint;
    v_statut_version text;
    v_etat_cycle text;
    v_juridique boolean;
    v_rang smallint;
    t RECORD;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF NEW.document_id <> OLD.document_id
           OR NEW.version_id <> OLD.version_id
           OR NEW.publie_par_id <> OLD.publie_par_id
           OR NEW.date_publication <> OLD.date_publication THEN
            RAISE EXCEPTION 'Publication %: document, version et auteur ne sont pas modifiables.', OLD.id
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
    END IF;

    IF NEW.etat <> 'PUBLIE' THEN
        RETURN NEW;
    END IF;

    SELECT v.document_id, v.statut INTO v_doc_version, v_statut_version
      FROM ged_version v WHERE v.id = NEW.version_id;
    IF v_doc_version IS DISTINCT FROM NEW.document_id THEN
        RAISE EXCEPTION 'Publication refusee : la version n''appartient pas au document.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF v_statut_version <> 'VALIDEE' THEN
        RAISE EXCEPTION 'Publication refusee : seule une version validee peut etre publiee.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    SELECT d.etat_cycle, d.est_juridique, n.rang
      INTO v_etat_cycle, v_juridique, v_rang
      FROM ged_document d
      JOIN ref_niveau_confidentialite n ON n.id = d.niveau_confidentialite_id
     WHERE d.id = NEW.document_id;
    IF v_etat_cycle <> 'ACTIF' THEN
        RAISE EXCEPTION 'Publication refusee : le document n''est pas actif (%).', v_etat_cycle
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    IF v_juridique THEN
        SELECT tj.numero, tj.titre_officiel, tj.date_texte, tj.autorite_id, tj.source,
               COALESCE(st.autorise_publication, false) AS statut_publiable
          INTO t
          FROM juridique_textejuridique tj
          LEFT JOIN ref_statut_juridique st ON st.id = tj.statut_id
         WHERE tj.document_id = NEW.document_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Publication refusee : aucune fiche juridique pour ce document.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF btrim(COALESCE(t.source, '')) = '' THEN
            RAISE EXCEPTION 'Publication refusee : la source du texte n''est pas renseignee.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF NOT t.statut_publiable THEN
            RAISE EXCEPTION 'Publication refusee : le statut juridique actuel n''autorise pas la publication.'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF btrim(COALESCE(t.numero, '')) = ''
           OR btrim(COALESCE(t.titre_officiel, '')) = ''
           OR t.date_texte IS NULL
           OR t.autorite_id IS NULL THEN
            RAISE EXCEPTION 'Publication refusee : metadonnees minimales incompletes (numero, titre, date du texte, autorite).'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
    ELSIF v_rang <> 1 THEN
        RAISE EXCEPTION 'Publication refusee : un document non juridique doit etre de niveau Public.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER publication_garde
BEFORE INSERT OR UPDATE ON publication_publication
FOR EACH ROW EXECUTE FUNCTION publication_garde();

CREATE OR REPLACE FUNCTION publication_non_supprimable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Une publication ne peut pas etre supprimee (publication %). Utilisez le retrait.', OLD.id
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER publication_non_supprimable
BEFORE DELETE ON publication_publication
FOR EACH ROW EXECUTE FUNCTION publication_non_supprimable();
"""

SUPPRIMER = """
DROP TRIGGER IF EXISTS publication_non_supprimable ON publication_publication;
DROP FUNCTION IF EXISTS publication_non_supprimable();
DROP TRIGGER IF EXISTS publication_garde ON publication_publication;
DROP FUNCTION IF EXISTS publication_garde();
"""


def creer_triggers(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(CREER, params=None)


def supprimer_triggers(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(SUPPRIMER, params=None)


class Migration(migrations.Migration):
    dependencies = [
        ("publication", "0001_initial"),
        ("ged", "0002_version_validee_immuable"),
        ("juridique", "0002_initial"),
        ("referentiels", "0002_donnees_initiales"),
    ]

    operations = [
        migrations.RunPython(creer_triggers, supprimer_triggers),
    ]
