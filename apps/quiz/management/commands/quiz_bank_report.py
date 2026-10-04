"""Сколько активных занятий в банке теста и где их меньше нормы (план адаптивного теста, 4.2, 4.5).

    python manage.py quiz_bank_report

Общие занятия считаются по типу, занятия областей — по области (их тип — main_type области).
Норма — config.TYPE_ITEMS и config.AREA_ITEMS. Выключенные занятия не считаются.
"""
from django.core.management.base import BaseCommand
from django.db.models import Count, Q

from apps.quiz import config
from apps.quiz.models import InterestArea, InterestType


class Command(BaseCommand):
    help = "Число активных занятий теста по типам и областям, нехватка относительно нормы"

    def handle(self, *args, **options):
        active = Q(quiz_items__is_active=True)
        types = InterestType.objects.annotate(items=Count("quiz_items", filter=active)).order_by("order")
        areas = (
            InterestArea.objects.select_related("main_type")
            .annotate(items=Count("quiz_items", filter=active))
            .order_by("main_type__order", "name")
        )
        short = []

        self.stdout.write(f"Общие занятия (норма {config.TYPE_ITEMS}):")
        for t in types:
            mark = self._mark(t.items, config.TYPE_ITEMS)
            if mark:
                short.append(t.name)
            self.stdout.write(f"  {t.code:<14} {t.name:<16} {t.items:>3}{mark}")

        self.stdout.write(f"\nЗанятия областей (норма {config.AREA_ITEMS}):")
        for a in areas:
            mark = self._mark(a.items, config.AREA_ITEMS)
            if mark:
                short.append(a.name)
            self.stdout.write(f"  {a.code:<14} {a.type_code or '—':<14} {a.items:>3}{mark}  {a.name}")

        total = sum(t.items for t in types) + sum(a.items for a in areas)
        self.stdout.write(f"\nВсего активных: {total}")
        if short:
            self.stdout.write(self.style.WARNING(f"Нехватка: {', '.join(short)}"))
        else:
            self.stdout.write(self.style.SUCCESS("Нехватки нет"))

    @staticmethod
    def _mark(count, norm):
        return f"  ← не хватает {norm - count}" if count < norm else ""
