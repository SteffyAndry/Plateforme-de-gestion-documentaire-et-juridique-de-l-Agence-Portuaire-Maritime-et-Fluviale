from django.db import migrations

CREER = """
CREATE OR REPLACE FUNCTION ged_version_validee_immuable() RETURNS trigger AS $$
BEGIN
    IF OLD.statut = 'VALIDEE' THEN
        RAISE EXCEPTION 'La version % (document %) est validee : modification et suppression interdites.',
            OLD.numero, OLD.document_id
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER ged_version_validee_immuable
BEFORE UPDATE OR DELETE ON ged_version
FOR EACH ROW EXECUTE FUNCTION ged_version_validee_immuable();
"""

SUPPRIMER = """
DROP TRIGGER IF EXISTS ged_version_validee_immuable ON ged_version;
DROP FUNCTION IF EXISTS ged_version_validee_immuable();
"""


def creer_trigger(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(CREER, params=None)


def supprimer_trigger(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(SUPPRIMER, params=None)


class Migration(migrations.Migration):
    dependencies = [
        ("ged", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(creer_trigger, supprimer_trigger),
    ]
