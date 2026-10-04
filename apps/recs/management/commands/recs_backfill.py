"""Один раз после слияния ветки feature/recs: «Мои интересы» по тесту для старых пользователей.

    python manage.py recs_backfill

Берёт пользователей, у которых есть результат нового теста (версия 2), но нет ни одной записи
UserInterest, и отмечает подходящие области последнего результата (apply_quiz). Результаты старого
теста (версия 1) пропускаются. Повторный запуск ничего не меняет: у кого записи уже есть, тех
команда пропускает.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from apps.quiz.services import latest_result
from apps.recs.interests import apply_quiz
from apps.recs.store import UserStore


class Command(BaseCommand):
    help = "Отметить «Мои интересы» по последнему тесту у пользователей, у которых их ещё нет"

    def handle(self, *args, **options):
        users = (
            get_user_model().objects
            .filter(quiz_results__version=2, interests__isnull=True)
            .distinct()
            .order_by("email")
        )
        filled = 0
        for user in users:
            store = UserStore(user)
            apply_quiz(store, latest_result(user))
            codes = sorted(store.get_all())
            if codes:
                filled += 1
                self.stdout.write(f"{user.email}: {', '.join(codes)}")
            else:
                self.stdout.write(f"{user.email}: тест без явного типа, ничего не отмечено")
        self.stdout.write(self.style.SUCCESS(f"Готово. Интересы записаны пользователям: {filled}"))
