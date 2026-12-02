from django.db import migrations, models
import django.db.models.deletion


def remplir_snapshots_historiques(apps, schema_editor):
    StatutHistorique = apps.get_model("juridique", "StatutHistorique")
    alias = schema_editor.connection.alias
    lot = []
    taille_lot = 500

    champs = [
        "texte_public_id_snapshot",
        "texte_numero_snapshot",
        "texte_titre_snapshot",
        "texte_date_snapshot",
    ]

    queryset = (
        StatutHistorique.objects.using(alias)
        .select_related("texte")
        .order_by("pk")
    )

    for historique in queryset.iterator(chunk_size=taille_lot):
        if not historique.texte_id:
            continue

        texte = historique.texte
        modifie = False

        if historique.texte_public_id_snapshot is None:
            historique.texte_public_id_snapshot = texte.public_id
            modifie = True

        if historique.texte_numero_snapshot is None:
            historique.texte_numero_snapshot = texte.numero
            modifie = True

        if historique.texte_titre_snapshot is None:
            historique.texte_titre_snapshot = texte.titre_officiel
            modifie = True

        if historique.texte_date_snapshot is None:
            historique.texte_date_snapshot = texte.date_texte
            modifie = True

        if modifie:
            lot.append(historique)

        if len(lot) >= taille_lot:
            StatutHistorique.objects.using(alias).bulk_update(
                lot, champs, batch_size=taille_lot
            )
            lot.clear()

    if lot:
        StatutHistorique.objects.using(alias).bulk_update(
            lot, champs, batch_size=taille_lot
        )


class Migration(migrations.Migration):

    dependencies = [
        ("juridique", "0002_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="statuthistorique",
            name="texte_date_snapshot",
            field=models.DateField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="statuthistorique",
            name="texte_numero_snapshot",
            field=models.CharField(blank=True, editable=False, max_length=100, null=True),
        ),
        migrations.AddField(
            model_name="statuthistorique",
            name="texte_public_id_snapshot",
            field=models.UUIDField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="statuthistorique",
            name="texte_titre_snapshot",
            field=models.CharField(blank=True, editable=False, max_length=500, null=True),
        ),
        migrations.RunPython(
            remplir_snapshots_historiques,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="statuthistorique",
            name="texte",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="historique_statuts",
                to="juridique.textejuridique",
            ),
        ),
    ]