from django.db import migrations, models
import django.db.models.deletion


def remplir_snapshots_publications(apps, schema_editor):
    Publication = apps.get_model("publication", "Publication")
    alias = schema_editor.connection.alias
    lot = []
    taille_lot = 500

    champs = [
        "document_public_id_snapshot",
        "document_titre_snapshot",
        "document_reference_snapshot",
        "version_numero_snapshot",
        "version_nom_original_snapshot",
        "version_mime_snapshot",
        "version_sha256_snapshot",
        "version_taille_octets_snapshot",
    ]

    queryset = (
        Publication.objects.using(alias)
        .select_related("document", "version")
        .order_by("pk")
    )

    for publication in queryset.iterator(chunk_size=taille_lot):
        modifie = False

        if publication.document_id:
            document = publication.document

            if publication.document_public_id_snapshot is None:
                publication.document_public_id_snapshot = document.public_id
                modifie = True

            if publication.document_titre_snapshot is None:
                publication.document_titre_snapshot = document.titre
                modifie = True

            if publication.document_reference_snapshot is None:
                publication.document_reference_snapshot = document.reference
                modifie = True

        if publication.version_id:
            version = publication.version

            if publication.version_numero_snapshot is None:
                publication.version_numero_snapshot = version.numero
                modifie = True

            if publication.version_nom_original_snapshot is None:
                publication.version_nom_original_snapshot = version.nom_original
                modifie = True

            if publication.version_mime_snapshot is None:
                publication.version_mime_snapshot = version.mime
                modifie = True

            if publication.version_sha256_snapshot is None:
                publication.version_sha256_snapshot = version.sha256
                modifie = True

            if publication.version_taille_octets_snapshot is None:
                publication.version_taille_octets_snapshot = version.taille_octets
                modifie = True

        if modifie:
            lot.append(publication)

        if len(lot) >= taille_lot:
            Publication.objects.using(alias).bulk_update(
                lot, champs, batch_size=taille_lot
            )
            lot.clear()

    if lot:
        Publication.objects.using(alias).bulk_update(
            lot, champs, batch_size=taille_lot
        )


class Migration(migrations.Migration):

    dependencies = [
        ("ged", "0004_purge_hmac_store"),
        ("publication", "0002_garde_publication"),
    ]

    operations = [
        migrations.AddField(
            model_name="publication",
            name="document_public_id_snapshot",
            field=models.UUIDField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="publication",
            name="document_reference_snapshot",
            field=models.CharField(blank=True, editable=False, max_length=255, null=True),
        ),
        migrations.AddField(
            model_name="publication",
            name="document_titre_snapshot",
            field=models.CharField(blank=True, editable=False, max_length=500, null=True),
        ),
        migrations.AddField(
            model_name="publication",
            name="version_mime_snapshot",
            field=models.CharField(blank=True, editable=False, max_length=127, null=True),
        ),
        migrations.AddField(
            model_name="publication",
            name="version_nom_original_snapshot",
            field=models.CharField(blank=True, editable=False, max_length=255, null=True),
        ),
        migrations.AddField(
            model_name="publication",
            name="version_numero_snapshot",
            field=models.PositiveIntegerField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="publication",
            name="version_sha256_snapshot",
            field=models.CharField(blank=True, editable=False, max_length=64, null=True),
        ),
        migrations.AddField(
            model_name="publication",
            name="version_taille_octets_snapshot",
            field=models.PositiveBigIntegerField(blank=True, editable=False, null=True),
        ),
        migrations.RunPython(
            remplir_snapshots_publications,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="publication",
            name="document",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="publications",
                to="ged.document",
            ),
        ),
        migrations.AlterField(
            model_name="publication",
            name="version",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="ged.version",
            ),
        ),
    ]