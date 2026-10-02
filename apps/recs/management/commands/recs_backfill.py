"""Один раз после слияния ветки feature/recs: «Мои интересы» по тесту для старых пользователей.

    python manage.py recs_backfill

Берёт пользователей, у которых есть результат теста, но нет ни одной записи UserInterest,
и отмечает области по последнему результату (apply_quiz). Повторный запуск ничего не меняет:
у кого записи уже есть, тех команда пропускает.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from apps.recs.interests import apply_quiz
from apps.recs.store import UserStore


class Command(BaseCommand):
    help = "Отметить «Мои интересы» по последнему тесту у пользователей, у которых их ещё нет"

    def handle(self, *args, **options):
        users = (
            get_user_model().objects
            .filter(quiz_results__isnull=False, interests__isnull=True)
            .distinct()
            .order_by("email")
        )
        filled = 0
        for user in users:
            store = UserStore(user)
            apply_quiz(store, user.quiz_results.first().scores)
            codes = sorted(store.get_all())
            if codes:
                filled += 1
                self.stdout.write(f"{user.email}: {', '.join(codes)}")
            else:
                self.stdout.write(f"{user.email}: тест без сильных типов, ничего не отмечено")
        self.stdout.write(self.style.SUCCESS(f"Готово. Интересы записаны пользователям: {filled}"))
