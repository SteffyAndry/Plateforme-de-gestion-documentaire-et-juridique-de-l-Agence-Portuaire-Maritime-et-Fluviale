from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0005_photo_profil"),
    ]

    operations = [
        migrations.AddField(
            model_name="utilisateur",
            name="mot_de_passe_secondaire",
            field=models.CharField(
                blank=True,
                default="",
                editable=False,
                max_length=128,
                verbose_name="mot de passe secondaire (haché)",
            ),
        ),
    ]
