from django.db import migrations

ROLES = [
    "ROLE_ADMIN_SYSTEME",
    "ROLE_ADMIN_APPLICATIF",
    "ROLE_AGENT_JURIDIQUE",
    "ROLE_RESPONSABLE_JURIDIQUE",
    "ROLE_AGENT_APMF",
]


def creer_roles(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    for nom in ROLES:
        Group.objects.get_or_create(name=nom)


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.RunPython(creer_roles, migrations.RunPython.noop),
    ]
