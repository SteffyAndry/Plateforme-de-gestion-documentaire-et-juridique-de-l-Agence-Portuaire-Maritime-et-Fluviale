from django.db import migrations

CREER = """
CREATE OR REPLACE FUNCTION workflow_transition_immuable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Le journal des transitions de workflow est en ajout seul (transition %).', OLD.id
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER workflow_transition_immuable
BEFORE UPDATE OR DELETE ON workflow_workflowtransition
FOR EACH ROW EXECUTE FUNCTION workflow_transition_immuable();
"""

SUPPRIMER = """
DROP TRIGGER IF EXISTS workflow_transition_immuable ON workflow_workflowtransition;
DROP FUNCTION IF EXISTS workflow_transition_immuable();
"""


def creer_trigger(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(CREER, params=None)


def supprimer_trigger(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(SUPPRIMER, params=None)


class Migration(migrations.Migration):
    dependencies = [
        ("workflow", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(creer_trigger, supprimer_trigger),
    ]
