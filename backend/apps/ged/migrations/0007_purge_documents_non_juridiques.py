from importlib import import_module

from django.db import migrations


# La migration 0006 reste la source de référence du SQL.
# On extrait uniquement la définition de la fonction de purge.
_precedente = import_module("apps.ged.migrations.0006_moteur_purge")
_source = _precedente.CREER

_signature = "CREATE OR REPLACE FUNCTION public.ged_purger_document("
_marqueur_fin = "$function$;"

if _source.count(_signature) != 1:
    raise RuntimeError(
        "La définition SQL de ged_purger_document doit apparaître exactement une fois."
    )

_debut = _source.index(_signature)
_fin_fonction = _source.find(_marqueur_fin, _debut)

if _fin_fonction < 0:
    raise RuntimeError("Fin de la fonction SQL introuvable.")

SQL_PURGE_UNIVERSELLE = _source[
    _debut : _fin_fonction + len(_marqueur_fin)
]


def remplacer_exactement(sql, ancien, nouveau, libelle):
    nombre = sql.count(ancien)
    if nombre != 1:
        raise RuntimeError(
            f"Bloc {libelle!r} attendu une fois, trouvé {nombre}."
        )
    return sql.replace(ancien, nouveau, 1)


_ANCIEN_VERROU_NATURE = """    IF v_document.est_juridique IS DISTINCT FROM TRUE THEN
        RAISE EXCEPTION
            'Seuls les documents juridiques peuvent etre purges.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;"""

_ANCIEN_VERROU_FICHE = """    IF v_texte_id IS NULL THEN
        RAISE EXCEPTION
            'La fiche juridique du document est absente.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;"""

_NOUVEAU_CONTROLE_FICHE = """    IF v_document.est_juridique IS TRUE AND v_texte_id IS NULL THEN
        RAISE EXCEPTION
            'La fiche juridique du document est absente.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    IF v_document.est_juridique IS DISTINCT FROM TRUE AND v_texte_id IS NOT NULL THEN
        RAISE EXCEPTION
            'Un document non juridique ne peut pas etre associe a une fiche juridique.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;"""

SQL_PURGE_UNIVERSELLE = remplacer_exactement(
    SQL_PURGE_UNIVERSELLE,
    _ANCIEN_VERROU_NATURE,
    "    -- La purge peut concerner tout type de document.\n",
    "verrou de nature juridique",
)

SQL_PURGE_UNIVERSELLE = remplacer_exactement(
    SQL_PURGE_UNIVERSELLE,
    _ANCIEN_VERROU_FICHE,
    _NOUVEAU_CONTROLE_FICHE,
    "obligation de fiche juridique",
)


# Vérification défensive : CREATE OR REPLACE doit conserver les ACL
# établies par 0006. Aucune instruction GRANT ou REVOKE ici.
SQL_VERIFIER_ACL = r"""
DO $acl$
DECLARE
    v_function oid;
BEGIN
    v_function :=
        'public.ged_purger_document(bigint,uuid,bigint,uuid,text,text)'::regprocedure;

    IF NOT has_function_privilege('jdoc_app', v_function, 'EXECUTE') THEN
        RAISE EXCEPTION
            'ACL invalide : jdoc_app doit pouvoir executer ged_purger_document.';
    END IF;

    IF has_function_privilege('jdoc_owner', v_function, 'EXECUTE') THEN
        RAISE EXCEPTION
            'ACL invalide : jdoc_owner ne doit pas executer directement ged_purger_document.';
    END IF;
END;
$acl$;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("ged", "0006_moteur_purge"),
    ]

    operations = [
        migrations.RunSQL(
            sql=_precedente.GARDE_OWNER,
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.RunSQL(
            sql=(
                "GRANT EXECUTE ON FUNCTION "
                "public.ged_purger_document(bigint,uuid,bigint,uuid,text,text) "
                "TO jdoc_owner;\n"
                + SQL_PURGE_UNIVERSELLE
                + "\nREVOKE EXECUTE ON FUNCTION "
                "public.ged_purger_document(bigint,uuid,bigint,uuid,text,text) "
                "FROM jdoc_owner;\n"
                + SQL_VERIFIER_ACL
            ),
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]