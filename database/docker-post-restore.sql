\set ON_ERROR_STOP on

-- Garantir le propriétaire prévu pour les migrations.
ALTER DATABASE jdoc OWNER TO jdoc_owner;

-- Reprendre le paramétrage de recherche français de la base source.
ALTER DATABASE jdoc SET default_text_search_config = 'public.fr_unaccent';

-- Réappliquer les droits prévus pour le compte applicatif.
REVOKE ALL ON DATABASE jdoc FROM PUBLIC;
GRANT CONNECT ON DATABASE jdoc TO jdoc_app;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO jdoc_app;

-- Préserver les droits des futurs objets créés par jdoc_owner.
ALTER DEFAULT PRIVILEGES FOR ROLE jdoc_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO jdoc_app;

ALTER DEFAULT PRIVILEGES FOR ROLE jdoc_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO jdoc_app;