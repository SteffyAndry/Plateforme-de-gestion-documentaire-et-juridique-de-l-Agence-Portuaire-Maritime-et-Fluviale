from django.db import migrations


def ensure_code_secours_table(apps, schema_editor):
    CodeSecours = apps.get_model("accounts", "CodeSecours")
    connection = schema_editor.connection
    nom_table = CodeSecours._meta.db_table

    with connection.cursor() as curseur:
        tables = set(connection.introspection.table_names(curseur))

    if nom_table not in tables:
        print(f"[MFA] Création de la table absente : {nom_table}")
        schema_editor.create_model(CodeSecours)
    else:
        print(f"[MFA] Table déjà présente : {nom_table}")

    with connection.cursor() as curseur:
        tables = set(connection.introspection.table_names(curseur))

    if nom_table not in tables:
        raise RuntimeError(
            f"La table {nom_table} est toujours absente."
        )

    print(f"[MFA] Table vérifiée : {nom_table}")


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0003_second_facteur_totp"),
    ]

    operations = [
        migrations.RunPython(
            ensure_code_secours_table,
            migrations.RunPython.noop,
        ),
    ]