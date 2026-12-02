from importlib import import_module

from django.db import migrations


_precedente = import_module(
    "apps.ged.migrations.0007_purge_documents_non_juridiques"
)

_garde = import_module(
    "apps.ged.migrations.0006_moteur_purge"
)


def _remplacer_une_fois(sql, ancien, nouveau, libelle):
    nombre = sql.count(ancien)
    if nombre != 1:
        raise RuntimeError(
            f"Bloc SQL {libelle!r} attendu une fois, trouve {nombre}."
        )
    return sql.replace(ancien, nouveau, 1)


SQL_PURGE_REVISEE = _precedente.SQL_PURGE_UNIVERSELLE

# 1. Supprimer le verrou et le refus lies a la regle de conservation.
_position_regle = SQL_PURGE_REVISEE.find(
    "    SELECT r.actif, r.sort_final"
)

if _position_regle < 0:
    raise RuntimeError("Lecture de la regle de conservation introuvable.")

_debut_regle = SQL_PURGE_REVISEE.rfind(
    "    -- Verrouille",
    0,
    _position_regle,
)

if _debut_regle < 0:
    _debut_regle = _position_regle

_fin_regle = SQL_PURGE_REVISEE.find(
    "    END IF;",
    _position_regle,
)

if _fin_regle < 0:
    raise RuntimeError("Fin du controle de regle introuvable.")

_fin_regle += len("    END IF;")

SQL_PURGE_REVISEE = (
    SQL_PURGE_REVISEE[:_debut_regle]
    + "    -- La regle de conservation est conservee dans les metadonnees.\n\n"
    + SQL_PURGE_REVISEE[_fin_regle:]
)

# 2. Retirer les conditions portant sur le sort final et l'echeance.
_debut_section4 = SQL_PURGE_REVISEE.find(
    "    -- 4. REGLE DE CONSERVATION ET ECHEANCE LOCALE"
)
_fin_section4 = SQL_PURGE_REVISEE.find(
    "    -- 5. PUBLICATIONS ACTIVES OU SUSPENDUES",
    _debut_section4,
)

if _debut_section4 < 0 or _fin_section4 < 0:
    raise RuntimeError("Section SQL de conservation introuvable.")

SQL_PURGE_REVISEE = (
    SQL_PURGE_REVISEE[:_debut_section4]
    + "    -- La conservation n'est pas un blocage de purge apres retrait.\n\n"
    + SQL_PURGE_REVISEE[_fin_section4:]
)

# 3. Declarer le compteur des relations qui seront detachees.
SQL_PURGE_REVISEE = _remplacer_une_fois(
    SQL_PURGE_REVISEE,
    "    v_notifications integer;\n",
    "    v_notifications integer;\n"
    "    v_relations integer;\n",
    "compteur de relations",
)

# 4. Retirer le refus SQL lorsque des relations existent.
_position_relation = SQL_PURGE_REVISEE.find(
    "        FROM public.juridique_relationjuridique r"
)

if _position_relation < 0:
    raise RuntimeError("Controle SQL des relations introuvable.")

_debut_relation = SQL_PURGE_REVISEE.rfind(
    "    IF EXISTS (",
    0,
    _position_relation,
)

_fin_relation = SQL_PURGE_REVISEE.find(
    "    END IF;",
    _position_relation,
)

if _debut_relation < 0 or _fin_relation < 0:
    raise RuntimeError("Bloc de refus des relations introuvable.")

_fin_relation += len("    END IF;")

SQL_PURGE_REVISEE = (
    SQL_PURGE_REVISEE[:_debut_relation]
    + "    -- Les relations seront archivees dans l'audit puis supprimees.\n\n"
    + SQL_PURGE_REVISEE[_fin_relation:]
)

# 5. Verrouiller les relations avant le controle des versions.
_marqueur_section7 = (
    "    -- 7. VERIFICATION DES VERSIONS ET DES FICHIERS"
)
_position_section7 = SQL_PURGE_REVISEE.find(_marqueur_section7)

if _position_section7 < 0:
    raise RuntimeError("Section 7 SQL introuvable.")

_bloc_verrou_relations = (
    "    -- Verrouille les relations juridiques avant leur suppression.\n"
    "    IF v_texte_id IS NOT NULL THEN\n"
    "        PERFORM 1\n"
    "          FROM public.juridique_relationjuridique r\n"
    "         WHERE r.texte_source_id = v_texte_id\n"
    "            OR r.texte_cible_id = v_texte_id\n"
    "         ORDER BY r.id\n"
    "         FOR UPDATE;\n"
    "    END IF;\n\n\n"
)

SQL_PURGE_REVISEE = (
    SQL_PURGE_REVISEE[:_position_section7]
    + _bloc_verrou_relations
    + SQL_PURGE_REVISEE[_position_section7:]
)

# 6. Supprimer uniquement les relations du texte cible.
#    L'autre texte et son document restent dans la base.
_ancre_fiche = (
    "    IF v_texte_id IS NOT NULL THEN\n"
    "        DELETE FROM public.juridique_textejuridique\n"
    "         WHERE id = v_texte_id;\n"
    "    END IF;"
)

_bloc_suppression_relations = (
    "    IF v_texte_id IS NOT NULL THEN\n"
    "        DELETE FROM public.juridique_relationjuridique\n"
    "         WHERE texte_source_id = v_texte_id\n"
    "            OR texte_cible_id = v_texte_id;\n\n"
    "        GET DIAGNOSTICS v_relations = ROW_COUNT;\n\n"
    "        DELETE FROM public.juridique_textejuridique\n"
    "         WHERE id = v_texte_id;\n"
    "    ELSE\n"
    "        v_relations := 0;\n"
    "    END IF;"
)

SQL_PURGE_REVISEE = _remplacer_une_fois(
    SQL_PURGE_REVISEE,
    _ancre_fiche,
    _bloc_suppression_relations,
    "suppression ciblee des relations",
)

# 7. Retourner le nombre de relations dans le compte rendu SQL.
SQL_PURGE_REVISEE = _remplacer_une_fois(
    SQL_PURGE_REVISEE,
    "        'nombre_historiques_detaches', v_historiques,\n",
    "        'nombre_historiques_detaches', v_historiques,\n"
    "        'nombre_relations_supprimees', v_relations,\n",
    "compte rendu des relations",
)

# 8. Verifications de securite de la fonction finale.
for interdit in (
    "La regle de conservation ne permet pas la destruction.",
    "Date explicite de fin de conservation absente.",
    "La periode de conservation n''est pas terminee.",
    "Le texte possede encore des relations juridiques.",
):
    if interdit in SQL_PURGE_REVISEE:
        raise RuntimeError(
            f"Ancien blocage SQL encore present : {interdit}"
        )

for obligatoire in (
    "ROLE_RESPONSABLE_JURIDIQUE",
    "publication_publication",
    "ged_fichier_purge_attente",
    "v_signature_attendue",
    "purge_context",
    "nombre_relations_supprimees",
):
    if obligatoire not in SQL_PURGE_REVISEE:
        raise RuntimeError(
            f"Protection SQL indispensable absente : {obligatoire}"
        )

# La coherence fiche/nature reste protegee.
if "v_document.est_juridique IS TRUE AND v_texte_id IS NULL" not in SQL_PURGE_REVISEE:
    raise RuntimeError("Controle d'integrite de la fiche juridique absent.")

if "v_document.est_juridique IS DISTINCT FROM TRUE AND v_texte_id IS NOT NULL" not in SQL_PURGE_REVISEE:
    raise RuntimeError("Controle de coherence du document standard absent.")

SQL_APPLIQUER = (
    "GRANT EXECUTE ON FUNCTION "
    "public.ged_purger_document(bigint,uuid,bigint,uuid,text,text) "
    "TO jdoc_owner;\n"
    + SQL_PURGE_REVISEE
    + "\nREVOKE EXECUTE ON FUNCTION "
    "public.ged_purger_document(bigint,uuid,bigint,uuid,text,text) "
    "FROM jdoc_owner;\n"
    + _precedente.SQL_VERIFIER_ACL
)


class Migration(migrations.Migration):
    dependencies = [
        ("ged", "0007_purge_documents_non_juridiques"),
    ]

    operations = [
        migrations.RunSQL(
            sql=_garde.GARDE_OWNER,
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.RunSQL(
            sql=SQL_APPLIQUER,
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
