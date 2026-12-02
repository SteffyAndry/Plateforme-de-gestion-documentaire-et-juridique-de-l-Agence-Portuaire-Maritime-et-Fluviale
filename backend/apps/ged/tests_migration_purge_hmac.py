from uuid import UUID

from django.db import connection
from django.test import TestCase, tag

from apps.ged import securite_purge


class MigrationPurgeHMACTests(TestCase):
    reset_sequences = False

    @tag("jdoc_owner_privileged")
    def test_schema_et_secret_prive_existent(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT to_regclass('jdoc_private.purge_secret')"
            )
            self.assertIsNotNone(cursor.fetchone()[0])

            cursor.execute("""
                SELECT id, octet_length(secret)
                FROM jdoc_private.purge_secret
            """)
            lignes = cursor.fetchall()

            self.assertEqual(len(lignes), 1)
            self.assertEqual(lignes[0], (1, 32))

    @tag("jdoc_owner_privileged")
    def test_secret_non_accessible_a_jdoc_app(self):
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    has_schema_privilege(
                        'jdoc_app',
                        'jdoc_private',
                        'USAGE'
                    ),
                    has_table_privilege(
                        'jdoc_app',
                        'jdoc_private.purge_secret',
                        'SELECT'
                    )
            """)

            usage, lecture = cursor.fetchone()

            self.assertFalse(usage)
            self.assertFalse(lecture)

    def test_table_secrete_appartient_a_jdoc_owner(self):
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT tableowner
                FROM pg_tables
                WHERE schemaname = 'jdoc_private'
                  AND tablename = 'purge_secret'
            """)

            self.assertEqual(cursor.fetchone()[0], "jdoc_owner")

    def test_pgcrypto_installee_dans_public(self):
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT n.nspname
                FROM pg_extension e
                JOIN pg_namespace n ON n.oid = e.extnamespace
                WHERE e.extname = 'pgcrypto'
            """)

            self.assertEqual(cursor.fetchone()[0], "public")

    @tag("jdoc_owner_privileged")
    def test_signature_postgresql_identique_a_python(self):
        parametres = {
            "transaction_id": 123456,
            "document_id": 42,
            "document_public_id": UUID(
                "12345678-1234-5678-1234-567812345678"
            ),
            "acteur_id": 19,
            "nonce": UUID(
                "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
            ),
        }

        message = securite_purge.construire_message(**parametres)
        signature_python = securite_purge.signer_autorisation(
            **parametres
        )

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT encode(
                    public.hmac(
                        %s::bytea,
                        secret,
                        'sha256'
                    ),
                    'hex'
                )
                FROM jdoc_private.purge_secret
                WHERE id = 1
                """,
                [message],
            )

            ligne = cursor.fetchone()

        self.assertIsNotNone(ligne)
        self.assertEqual(ligne[0], signature_python)