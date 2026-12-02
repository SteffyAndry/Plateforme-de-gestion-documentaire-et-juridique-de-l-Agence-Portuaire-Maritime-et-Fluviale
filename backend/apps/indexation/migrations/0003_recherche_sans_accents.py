from django.db import migrations

CREER = """
-- Configuration français sans accents (déjà présente dans la base jdoc ; créée ici si absente, par exemple en test)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM pg_ts_config c
          JOIN pg_namespace n ON n.oid = c.cfgnamespace
         WHERE c.cfgname = 'fr_unaccent' AND n.nspname = 'public'
    ) THEN
        CREATE TEXT SEARCH CONFIGURATION public.fr_unaccent (COPY = pg_catalog.french);
        ALTER TEXT SEARCH CONFIGURATION public.fr_unaccent
            ALTER MAPPING FOR hword, hword_part, word
            WITH unaccent, french_stem;
    END IF;
END
$$;

-- Documents : titre, référence, mots-clés, description, source
CREATE OR REPLACE FUNCTION ged_document_search_vector_update() RETURNS trigger AS $$
BEGIN
    NEW.search_vector :=
        setweight(to_tsvector('public.fr_unaccent', COALESCE(NEW.titre, '')), 'A')
        || setweight(to_tsvector('public.fr_unaccent',
               COALESCE(NEW.reference, '') || ' ' ||
               COALESCE((SELECT string_agg(m.libelle, ' ')
                           FROM ged_document_mots_cles dm
                           JOIN ged_motcle m ON m.id = dm.motcle_id
                          WHERE dm.document_id = NEW.id), '')), 'B')
        || setweight(to_tsvector('public.fr_unaccent', COALESCE(NEW.description, '')), 'C')
        || setweight(to_tsvector('public.fr_unaccent', COALESCE(NEW.source, '')), 'D');
    RETURN NEW;
END
$$ LANGUAGE plpgsql;

-- Un changement de mots-clés recalcule le vecteur du document
CREATE OR REPLACE FUNCTION ged_document_mots_cles_reindex() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        UPDATE ged_document SET updated_at = updated_at WHERE id = OLD.document_id;
    ELSE
        UPDATE ged_document SET updated_at = updated_at WHERE id = NEW.document_id;
    END IF;
    RETURN NULL;
END
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS ged_document_mots_cles_reindex ON ged_document_mots_cles;
CREATE TRIGGER ged_document_mots_cles_reindex
AFTER INSERT OR DELETE ON ged_document_mots_cles
FOR EACH ROW EXECUTE FUNCTION ged_document_mots_cles_reindex();

-- Textes juridiques : titre officiel, numéro, référence de publication, objet, source
CREATE OR REPLACE FUNCTION juridique_texte_search_vector_update() RETURNS trigger AS $$
BEGIN
    NEW.search_vector :=
        setweight(to_tsvector('public.fr_unaccent', COALESCE(NEW.titre_officiel, '')), 'A')
        || setweight(to_tsvector('public.fr_unaccent',
               COALESCE(NEW.numero, '') || ' ' || COALESCE(NEW.reference_publication, '')), 'B')
        || setweight(to_tsvector('public.fr_unaccent', COALESCE(NEW.objet, '')), 'C')
        || setweight(to_tsvector('public.fr_unaccent', COALESCE(NEW.source, '')), 'D');
    RETURN NEW;
END
$$ LANGUAGE plpgsql;

-- Contenu des versions : texte natif et texte OCR
CREATE OR REPLACE FUNCTION indexation_contenu_vecteur() RETURNS trigger AS $$
BEGIN
    NEW.search_vector :=
        setweight(to_tsvector('public.fr_unaccent', COALESCE(NEW.texte_natif, '')), 'B')
        || setweight(to_tsvector('public.fr_unaccent', COALESCE(NEW.texte_ocr, '')), 'C');
    NEW.indexe_le := now();
    RETURN NEW;
END
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS indexation_contenu_vecteur ON indexation_contenuindexe;
CREATE TRIGGER indexation_contenu_vecteur
BEFORE INSERT OR UPDATE OF texte_natif, texte_ocr ON indexation_contenuindexe
FOR EACH ROW EXECUTE FUNCTION indexation_contenu_vecteur();

-- Recherche par numéro, référence ou fragment (ILIKE) et par similarité
CREATE INDEX IF NOT EXISTS ged_document_reference_trgm
    ON ged_document USING gin (reference gin_trgm_ops);
CREATE INDEX IF NOT EXISTS juridique_texte_numero_trgm
    ON juridique_textejuridique USING gin (numero gin_trgm_ops);
CREATE INDEX IF NOT EXISTS juridique_texte_titre_trgm
    ON juridique_textejuridique USING gin (titre_officiel gin_trgm_ops);
CREATE INDEX IF NOT EXISTS juridique_texte_reference_trgm
    ON juridique_textejuridique USING gin (reference_publication gin_trgm_ops);

-- Recalcul des vecteurs des lignes existantes (déclenche les triggers)
UPDATE ged_document SET titre = titre;
UPDATE juridique_textejuridique SET titre_officiel = titre_officiel;
"""

SUPPRIMER = """
DROP INDEX IF EXISTS juridique_texte_reference_trgm;
DROP INDEX IF EXISTS juridique_texte_titre_trgm;
DROP INDEX IF EXISTS juridique_texte_numero_trgm;
DROP INDEX IF EXISTS ged_document_reference_trgm;
DROP TRIGGER IF EXISTS indexation_contenu_vecteur ON indexation_contenuindexe;
DROP FUNCTION IF EXISTS indexation_contenu_vecteur();
DROP TRIGGER IF EXISTS ged_document_mots_cles_reindex ON ged_document_mots_cles;
DROP FUNCTION IF EXISTS ged_document_mots_cles_reindex();

CREATE OR REPLACE FUNCTION ged_document_search_vector_update() RETURNS trigger AS $$
BEGIN
    NEW.search_vector :=
        setweight(to_tsvector('french', coalesce(NEW.titre, '')), 'A') ||
        setweight(to_tsvector('french', coalesce(NEW.reference, '')), 'B') ||
        setweight(to_tsvector('french', coalesce(NEW.description, '')), 'C');
    RETURN NEW;
END
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION juridique_texte_search_vector_update() RETURNS trigger AS $$
BEGIN
    NEW.search_vector :=
        setweight(to_tsvector('french', coalesce(NEW.titre_officiel, '')), 'A') ||
        setweight(to_tsvector('french', coalesce(NEW.numero, '')), 'B') ||
        setweight(to_tsvector('french', coalesce(NEW.objet, '')), 'C');
    RETURN NEW;
END
$$ LANGUAGE plpgsql;
"""


def appliquer(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(CREER, params=None)


def annuler(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(SUPPRIMER, params=None)


class Migration(migrations.Migration):
    dependencies = [
        ("indexation", "0002_tables_contenu_traitement"),
        ("ged", "0002_version_validee_immuable"),
        ("juridique", "0002_initial"),
    ]

    operations = [
        migrations.RunPython(appliquer, annuler),
    ]
