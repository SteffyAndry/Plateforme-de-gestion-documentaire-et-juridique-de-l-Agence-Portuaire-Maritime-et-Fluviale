import os

from django.db import connections
from django.test.runner import DiscoverRunner


class ApplicationRoleDiscoverRunner(DiscoverRunner):
    """
    Crée la base temporaire avec le propriétaire, puis exécute les tests
    avec le rôle applicatif réel.

    Le rôle propriétaire est restauré avant la destruction de la base.
    """

    def _switch_credentials(self, credentials):
        for alias, (username, password) in credentials.items():
            db = connections[alias]
            db.close()
            db.settings_dict["USER"] = username
            db.settings_dict["PASSWORD"] = password
            db.ensure_connection()

    def _prepare_application_privileges(self):
        """
        Reproduit les ACL de jdoc_app dans la base temporaire uniquement.

        Cette méthode est appelée avec la connexion jdoc_owner,
        après les migrations et avant le passage au rôle applicatif.
        """
        with connections["default"].cursor() as cursor:
            # Droits applicatifs constatés dans la base réelle.
            cursor.execute(
                "GRANT USAGE ON SCHEMA public TO jdoc_app"
            )

            cursor.execute(
                """
                GRANT SELECT, INSERT, UPDATE, DELETE
                ON ALL TABLES IN SCHEMA public
                TO jdoc_app
                """
            )

            # Le journal d'audit est append-only.
            cursor.execute(
                """
                REVOKE UPDATE, DELETE
                ON TABLE public.audit_auditlog
                FROM jdoc_app
                """
            )

            cursor.execute(
                """
                GRANT USAGE, SELECT
                ON ALL SEQUENCES IN SCHEMA public
                TO jdoc_app
                """
            )

            # Le secret et le contexte privé ne sont jamais accessibles
            # au rôle applicatif, ni par héritage de PUBLIC.
            cursor.execute(
                """
                REVOKE ALL PRIVILEGES
                ON SCHEMA jdoc_private
                FROM PUBLIC, jdoc_app
                """
            )

            cursor.execute(
                """
                REVOKE ALL PRIVILEGES
                ON ALL TABLES IN SCHEMA jdoc_private
                FROM PUBLIC, jdoc_app
                """
            )

        print(
            "[TEST-PURGE] ACL applicatives reproduites "
            "dans la base temporaire uniquement."
        )

    def _verify_application_role(self):
        db = connections["default"]

        with db.cursor() as cursor:
            cursor.execute("""
                SELECT
                    current_user,
                    current_database(),

                    has_function_privilege(
                        current_user,
                        'public.ged_purger_document(bigint,uuid,bigint,uuid,text,text)',
                        'EXECUTE'
                    ),

                    has_function_privilege(
                        current_user,
                        'public.ged_verrouiller_purge_versions()',
                        'EXECUTE'
                    ),

                    has_table_privilege(
                        current_user,
                        'public.ref_niveau_confidentialite',
                        'SELECT'
                    ),

                    has_table_privilege(
                        current_user,
                        'public.audit_auditlog',
                        'INSERT'
                    ),

                    has_table_privilege(
                        current_user,
                        'public.audit_auditlog',
                        'UPDATE'
                    ),

                    has_table_privilege(
                        current_user,
                        'public.audit_auditlog',
                        'DELETE'
                    ),

                    has_schema_privilege(
                        current_user,
                        'jdoc_private',
                        'USAGE'
                    ),

                    COALESCE((
                        SELECT has_table_privilege(
                            current_user,
                            c.oid,
                            'SELECT'
                        )
                        FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE n.nspname = 'jdoc_private'
                          AND c.relname = 'purge_secret'
                    ), FALSE)
            """)

            (
                actual_user,
                database_name,
                can_purge,
                can_lock,
                can_read_referentiel,
                can_insert_audit,
                can_update_audit,
                can_delete_audit,
                can_use_private_schema,
                can_read_private_secret,
            ) = cursor.fetchone()

        expected_user = os.environ["JDOC_TEST_APP_USER"]

        if actual_user != expected_user:
            raise RuntimeError(
                "La connexion de test n'utilise pas le r?le applicatif attendu."
            )

        echecs = []

        if not can_purge:
            echecs.append("EXECUTE sur ged_purger_document absent")

        if not can_lock:
            echecs.append("EXECUTE sur ged_verrouiller_purge_versions absent")

        if not can_read_referentiel:
            echecs.append("SELECT sur ref_niveau_confidentialite absent")

        if not can_insert_audit:
            echecs.append("INSERT sur audit_auditlog absent")

        if can_update_audit:
            echecs.append("UPDATE sur audit_auditlog doit ?tre interdit")

        if can_delete_audit:
            echecs.append("DELETE sur audit_auditlog doit ?tre interdit")

        if can_use_private_schema:
            echecs.append("USAGE sur le sch?ma jdoc_private doit ?tre interdit")

        if can_read_private_secret:
            echecs.append("SELECT sur jdoc_private.purge_secret doit ?tre interdit")

        if echecs:
            raise RuntimeError(
                "V?rification des ACL de jdoc_app ?chou?e : "
                + " ; ".join(echecs)
            )

        print(
            f"[TEST-PURGE] Connexion confirm?e : r?le={actual_user}, "
            f"base temporaire={database_name}"
        )
        print(
            "[TEST-PURGE] EXECUTE purge=True, EXECUTE verrou=True, "
            "SELECT r?f?rentiel=True"
        )
        print(
            "[TEST-PURGE] Audit : INSERT=True, UPDATE=False, DELETE=False"
        )
        print(
            "[TEST-PURGE] jdoc_private : USAGE=False, "
            "SELECT purge_secret=False"
        )

    def setup_databases(self, **kwargs):
        app_user = os.environ.get("JDOC_TEST_APP_USER", "").strip()
        app_password = os.environ.get("JDOC_TEST_APP_PASSWORD", "")

        if not app_user or not app_password:
            raise RuntimeError(
                "Les identifiants temporaires du rôle applicatif sont absents."
            )

        # Cette étape s'exécute encore sous le propriétaire.
        old_config = super().setup_databases(**kwargs)

        self._owner_credentials = {
            alias: (
                connections[alias].settings_dict["USER"],
                connections[alias].settings_dict["PASSWORD"],
            )
            for alias in connections
        }

        try:
            # Toujours sous jdoc_owner : les migrations sont déjà terminées.
            self._prepare_application_privileges()

            self._switch_credentials({
                alias: (app_user, app_password)
                for alias in self._owner_credentials
            })
            self._verify_application_role()
        except Exception:
            self._switch_credentials(self._owner_credentials)
            super().teardown_databases(old_config)
            raise

        return old_config

    def teardown_databases(self, old_config, **kwargs):
        # Restaurer le propriétaire avant le nettoyage de la base temporaire.
        if hasattr(self, "_owner_credentials"):
            self._switch_credentials(self._owner_credentials)

        return super().teardown_databases(old_config, **kwargs)