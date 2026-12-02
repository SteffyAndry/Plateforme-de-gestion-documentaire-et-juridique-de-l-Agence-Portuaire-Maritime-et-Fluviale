from django.db import migrations

# --- SQL POUR GED_DOCUMENT ---
SQL_GED_FORWARD = """
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

ALTER TABLE ged_document ADD COLUMN IF NOT EXISTS search_vector tsvector;
CREATE INDEX IF NOT EXISTS ged_document_search_vector_idx ON ged_document USING GIN (search_vector);
CREATE INDEX IF NOT EXISTS ged_document_titre_trgm_idx ON ged_document USING GIN (titre gin_trgm_ops);

CREATE OR REPLACE FUNCTION ged_document_search_vector_update() RETURNS trigger AS $$
BEGIN
    NEW.search_vector :=
        setweight(to_tsvector('french', coalesce(NEW.titre, '')), 'A') ||
        setweight(to_tsvector('french', coalesce(NEW.reference, '')), 'B') ||
        setweight(to_tsvector('french', coalesce(NEW.description, '')), 'C');
    RETURN NEW;
END
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS ged_document_search_vector_update ON ged_document;
CREATE TRIGGER ged_document_search_vector_update
BEFORE INSERT OR UPDATE ON ged_document
FOR EACH ROW EXECUTE FUNCTION ged_document_search_vector_update();

UPDATE ged_document SET search_vector =
    setweight(to_tsvector('french', coalesce(titre, '')), 'A') ||
    setweight(to_tsvector('french', coalesce(reference, '')), 'B') ||
    setweight(to_tsvector('french', coalesce(description, '')), 'C');
"""

SQL_GED_REVERSE = """
DROP TRIGGER IF EXISTS ged_document_search_vector_update ON ged_document;
DROP FUNCTION IF EXISTS ged_document_search_vector_update();
DROP INDEX IF EXISTS ged_document_titre_trgm_idx;
DROP INDEX IF EXISTS ged_document_search_vector_idx;
ALTER TABLE ged_document DROP COLUMN IF EXISTS search_vector;
"""

# --- SQL POUR JURIDIQUE_TEXTEJURIDIQUE ---
# --- SQL POUR JURIDIQUE_TEXTEJURIDIQUE ---
SQL_JUR_FORWARD = """
ALTER TABLE juridique_textejuridique ADD COLUMN IF NOT EXISTS search_vector tsvector;
CREATE INDEX IF NOT EXISTS juridique_texte_search_vector_idx ON juridique_textejuridique USING GIN (search_vector);

CREATE OR REPLACE FUNCTION juridique_texte_search_vector_update() RETURNS trigger AS $$
BEGIN
    NEW.search_vector :=
        setweight(to_tsvector('french', coalesce(NEW.titre_officiel, '')), 'A') ||
        setweight(to_tsvector('french', coalesce(NEW.numero, '')), 'B') ||
        setweight(to_tsvector('french', coalesce(NEW.objet, '')), 'C');
    RETURN NEW;
END
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS juridique_texte_search_vector_update ON juridique_textejuridique;
CREATE TRIGGER juridique_texte_search_vector_update
BEFORE INSERT OR UPDATE ON juridique_textejuridique
FOR EACH ROW EXECUTE FUNCTION juridique_texte_search_vector_update();

UPDATE juridique_textejuridique SET search_vector =
    setweight(to_tsvector('french', coalesce(titre_officiel, '')), 'A') ||
    setweight(to_tsvector('french', coalesce(numero, '')), 'B') ||
    setweight(to_tsvector('french', coalesce(objet, '')), 'C');
"""

SQL_JUR_REVERSE = """
DROP TRIGGER IF EXISTS juridique_texte_search_vector_update ON juridique_textejuridique;
DROP FUNCTION IF EXISTS juridique_texte_search_vector_update();
DROP INDEX IF EXISTS juridique_texte_search_vector_idx;
ALTER TABLE juridique_textejuridique DROP COLUMN IF EXISTS search_vector;
"""

class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ('ged', '0002_version_validee_immuable'),
                   ('juridique', '0002_initial'),
    ]

    operations = [
        migrations.RunSQL(SQL_GED_FORWARD, SQL_GED_REVERSE),
        migrations.RunSQL(SQL_JUR_FORWARD, SQL_JUR_REVERSE),
    ]
