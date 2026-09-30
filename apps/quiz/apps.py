from django.apps import AppConfig


class QuizConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.quiz"
    verbose_name = "Тест по профориентации"

    def ready(self):
        # Подключаем обработчики сигналов (перенос результата гостя при входе)
        from . import signals  # noqa: F401
