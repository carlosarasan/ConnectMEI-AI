from django.apps import AppConfig


class GrafoConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "grafo"
    verbose_name = "Grafo"

    def ready(self):
        from .signals import conectar
        conectar()
