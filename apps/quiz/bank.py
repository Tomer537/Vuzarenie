"""Банк занятий из базы → engine.Bank. Единственное место, где движок встречается с моделями."""
from .engine import Bank, Item
from .models import InterestArea, InterestType, QuizItem


def load_bank(include_inactive=False):
    """Активные занятия (для quiz_explain — все) и типы с их областями по main_type.

    Порядок типов — как в админке (order), областей — как в базе (pk).
    Область без main_type в тест не попадает: её тип неизвестен.
    """
    type_areas = {code: [] for code in InterestType.objects.order_by("order").values_list("code", flat=True)}
    for code, type_code in (
        InterestArea.objects.filter(main_type__isnull=False).order_by("pk").values_list("code", "main_type__code")
    ):
        type_areas[type_code].append(code)

    rows = QuizItem.objects.select_related("interest_type", "area__main_type")
    if not include_inactive:
        rows = rows.filter(is_active=True)
    items = {}
    for row in rows:
        if row.area_id:
            if row.area.main_type_id:
                items[row.id] = Item(row.id, row.area.main_type.code, row.area.code)
        else:
            items[row.id] = Item(row.id, row.interest_type.code)
    return Bank(items, type_areas)
