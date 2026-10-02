from django.apps import AppConfig


class RecsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.recs"
    verbose_name = "Рекомендации"

    def ready(self):
        # Перенос интересов и предпочтений гостя в профиль при входе
        from . import signals  # noqa: F401
