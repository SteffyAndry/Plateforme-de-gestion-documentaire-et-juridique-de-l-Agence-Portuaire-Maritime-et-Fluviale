import hmac
import re

from pathlib import Path

from django.conf import settings
from django.db import migrations


SQL_GARDE_OWNER = """
DO $guard$
BEGIN
    IF current_user IS DISTINCT FROM 'jdoc_owner' THEN
        RAISE EXCEPTION
            'Purge security migration requires jdoc_owner.';
    END IF;
END;
$guard$;
"""

SQL_EXTENSION = """
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA public;
"""

SQL_SCHEMA = """
CREATE SCHEMA jdoc_private AUTHORIZATION jdoc_owner;
"""

SQL_PRIVILEGES_SCHEMA = """
REVOKE ALL ON SCHEMA jdoc_private FROM PUBLIC;
REVOKE ALL ON SCHEMA jdoc_private FROM jdoc_app;
"""

SQL_PRIVILEGES_PAR_DEFAUT = """
ALTER DEFAULT PRIVILEGES FOR ROLE jdoc_owner IN SCHEMA jdoc_private
REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
"""

SQL_TABLE = """
CREATE TABLE jdoc_private.purge_secret (
    id SMALLINT PRIMARY KEY CHECK (id = 1),
    secret BYTEA NOT NULL CHECK (octet_length(secret) = 32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
"""

SQL_PRIVILEGES_TABLE = """
REVOKE ALL ON TABLE jdoc_private.purge_secret FROM PUBLIC;
REVOKE ALL ON TABLE jdoc_private.purge_secret FROM jdoc_app;
"""

SQL_COMMENTAIRE = """
COMMENT ON TABLE jdoc_private.purge_secret IS
'Private HMAC secret used for GED purge authorization.';
"""


def installer_secret(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        raise RuntimeError("PostgreSQL is required for purge HMAC storage.")

    chemin_configure = getattr(
        settings,
        "JDOC_PURGE_HMAC_KEY_FILE",
        "",
    )

    if not chemin_configure:
        raise RuntimeError("JDOC_PURGE_HMAC_KEY_FILE is not configured.")

    chemin = Path(chemin_configure).expanduser()

    try:
        valeur = chemin.read_text(encoding="ascii").strip()
    except OSError as erreur:
        raise RuntimeError("The purge HMAC key file is inaccessible.") from erreur

    if not re.fullmatch(r"[0-9a-f]{64}", valeur):
        raise RuntimeError("Invalid 256-bit HMAC key file format.")

    secret = bytes.fromhex(valeur)

    if len(secret) != 32:
        raise RuntimeError("The HMAC key must contain exactly 32 bytes.")

    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT current_user")
        utilisateur = cursor.fetchone()[0]

        if utilisateur != "jdoc_owner":
            raise RuntimeError("Secret installation requires jdoc_owner.")

        cursor.execute("""
            SELECT secret
            FROM jdoc_private.purge_secret
            WHERE id = 1
            FOR UPDATE
        """)

        existant = cursor.fetchone()

        if existant is not None:
            secret_existant = bytes(existant[0])

            if not hmac.compare_digest(secret_existant, secret):
                raise RuntimeError(
                    "A different HMAC secret already exists. "
                    "Automatic replacement is forbidden."
                )
            return

        cursor.execute(
            """
            INSERT INTO jdoc_private.purge_secret (id, secret)
            VALUES (1, %s)
            """,
            [secret],
        )


class Migration(migrations.Migration):

    dependencies = [
        ("ged", "0003_fichier_purge_en_attente"),
    ]

    operations = [
        migrations.RunSQL(
            SQL_GARDE_OWNER,
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.RunSQL(
            SQL_EXTENSION,
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.RunSQL(
            SQL_SCHEMA,
            reverse_sql="DROP SCHEMA jdoc_private;",
        ),
        migrations.RunSQL(
            SQL_PRIVILEGES_SCHEMA,
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.RunSQL(
            SQL_PRIVILEGES_PAR_DEFAUT,
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.RunSQL(
            SQL_TABLE,
            reverse_sql="DROP TABLE jdoc_private.purge_secret;",
        ),
        migrations.RunSQL(
            SQL_PRIVILEGES_TABLE,
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.RunSQL(
            SQL_COMMENTAIRE,
            reverse_sql="""
                COMMENT ON TABLE jdoc_private.purge_secret IS NULL;
            """,
        ),
        migrations.RunPython(
            installer_secret,
            reverse_code=migrations.RunPython.noop,
        ),
    ]