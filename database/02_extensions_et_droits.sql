\set ON_ERROR_STOP on

-- Extensions (superutilisateur requis)
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- Recherche plein texte : français, sans accents
CREATE TEXT SEARCH CONFIGURATION public.fr_unaccent (COPY = pg_catalog.french);
ALTER TEXT SEARCH CONFIGURATION public.fr_unaccent
    ALTER MAPPING FOR hword, hword_part, word
    WITH unaccent, french_stem;

ALTER DATABASE jdoc SET default_text_search_config = 'public.fr_unaccent';

-- Droits : le compte applicatif ne peut pas modifier la structure
REVOKE ALL ON DATABASE jdoc FROM PUBLIC;
GRANT CONNECT ON DATABASE jdoc TO jdoc_app;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO jdoc_app;

ALTER DEFAULT PRIVILEGES FOR ROLE jdoc_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO jdoc_app;
ALTER DEFAULT PRIVILEGES FOR ROLE jdoc_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO jdoc_app;