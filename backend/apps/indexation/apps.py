from django.apps import AppConfig

class IndexationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.indexation"
    label = "indexation"
    verbose_name = "Moteur de Recherche"
