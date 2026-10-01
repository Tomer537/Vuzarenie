from django.apps import AppConfig


class PodborConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.podbor"
    verbose_name = "Подбор программ"

    def ready(self):
        # Перенос баллов ЕГЭ гостя в профиль при входе
        from . import signals  # noqa: F401
