"""Следующий шаг пути «баллы → интересы → подбор» (визуальный план v3, 13, главная).

Новичка ведём по порядку, без возвращения на главную; тех, у кого шаг уже пройден, не гоняем по кругу.
"""
from django.urls import reverse


def interests_done(profile):
    """Шаг «Интересы» пройден: есть результат теста или отмеченные области."""
    return bool(profile.type_scores) or bool(profile.interests_on)


def podbor_step():
    """Все шаги пройдены (или это правка уже введённого): сразу в подбор."""
    return {"key": "podbor", "url": reverse("podbor"), "label": "Подобрать программы"}


def next_step(profile, after):
    """Куда вести после шага after («exams» — баллы сохранены, «quiz» — тест пройден).

    Возвращает {"key": "quiz" | "exams" | "podbor", "url", "label"}. Все шаги пройдены — подбор.
    После баллов непройденные интересы ведут в тест, после теста непройденные баллы — на ввод баллов.
    """
    if after == "exams" and not interests_done(profile):
        return {"key": "quiz", "url": reverse("quiz"), "label": "Дальше: пройти тест"}
    if after == "quiz" and not profile.has_exams:
        return {"key": "exams", "url": reverse("exams"), "label": "Дальше: ввести баллы"}
    return podbor_step()
