"""Проходные баллы по годам для строк программ (docs/Визуальный-план-v4.md, раздел 8: «Проходной по годам»).

Сервер сам считает точки линий, шаблон только вставляет их в <svg>.
Здесь нет request и шаблонов, поэтому функции легко проверять тестами.
"""
from django.core.cache import cache
from django.db.models import Max

from .models import PassingScore

# Размеры графиков (совпадают с viewBox в шаблоне _chart_line.html)
FULL = {"width": 320, "height": 120, "top": 10, "bottom": 100, "pad": 8}
MINI = {"width": 160, "height": 48, "top": 4, "bottom": 44, "pad": 4}
# Линия «Проходной по годам» в строке программы на странице вуза (PROMPT 6.7): 100×38, без осей и подписей
SPARK = {"width": 100, "height": 38, "top": 4, "bottom": 34, "pad": 4}

# Ось Y не уже этой доли максимального балла
MIN_SPAN_SHARE = 0.12


def score_chart(scores, size=FULL):
    """Данные графика по проходным баллам одной программы.

    scores — PassingScore программы (например, program.scores.all()).
    Возвращает словарь:
      has_chart     — True, если есть хотя бы два года (иначе рисуем только число)
      budget_points — строка для <polyline points="…"> (бюджет), "" если меньше двух точек
      paid_points   — то же для платного
      last_x, last_y — точка-маркер на последнем годе (бюджет, если есть, иначе платное)
      years         — [{"year": 2024, "x": 160.0}, …] для подписей под графиком
      budget_values — [{"year", "score", "x", "y"}, …] точки бюджетной линии по годам (числа у точек графика);
                      пусто, если графика нет или бюджетных точек меньше двух
      year_count    — сколько лет с проходными (бюджет и платное вместе);
      history       — [{"label": "бюджет", "values": [{"year", "score"}, …]}, …] по годам, для текста вместо
                      графика при двух годах; платное — только если оно есть;
      latest        — {"year", "score", "place_type", "label"} — крупное число над графиком
      label         — текст для aria-label: «Проходной балл, бюджет: 2023 — 259, 2024 — 284…»
      table         — строки таблицы «Год, Места, Бюджет, Платное», свежие сверху
      source_url, checked_at — источник и дата проверки самой свежей записи (подпись под графиком)
      width, height — размеры для viewBox
    """
    budget, paid, places = {}, {}, {}
    fresh = None  # самая свежая запись: из неё берём источник и дату проверки
    for s in scores:
        if s.score is None:
            continue
        if fresh is None or (s.year, s.checked_at) > (fresh.year, fresh.checked_at):
            fresh = s
        if s.place_type == "budget":
            budget[s.year] = s.score
            places[s.year] = s.places
        else:
            paid[s.year] = s.score

    years = sorted(set(budget) | set(paid))
    result = {
        "has_chart": False,
        "budget_points": "", "paid_points": "", "budget_values": [],
        "last_x": None, "last_y": None,
        "years": [], "year_count": len(years), "history": [], "latest": None, "label": "",
        "table": [
            {"year": y, "places": places.get(y), "budget": budget.get(y), "paid": paid.get(y)}
            for y in reversed(years)
        ],
        "width": size["width"], "height": size["height"],
        "source_url": fresh.source_url if fresh else "",
        "checked_at": fresh.checked_at if fresh else None,
    }
    if not years:
        return result

    # Крупное число: последний год, бюджет важнее платного
    series, kind = (budget, "budget") if budget else (paid, "paid")
    last_year = max(series)
    result["latest"] = {
        "year": last_year,
        "score": series[last_year],
        "place_type": kind,
        "label": "бюджет" if kind == "budget" else "платное",
    }
    result["label"] = _label(budget, paid)
    result["history"] = [
        {"label": label, "values": [{"year": y, "score": v} for y, v in sorted(data.items())]}
        for label, data in (("бюджет", budget), ("платное", paid)) if data
    ]

    if len(years) < 2:
        return result

    # Масштаб: X — годы равномерно, Y — от минимального до максимального балла
    values = list(budget.values()) + list(paid.values())
    low, high = min(values), max(values)
    # Минимальный размах оси: иначе +2 за год растянется на всю высоту и выглядит как резкий рост.
    # Шкала центрируется вокруг данных (одинаковые баллы — линия по центру)
    min_span = max(high * MIN_SPAN_SHARE, 2)
    if high - low < min_span:
        centre = (low + high) / 2
        low, high = centre - min_span / 2, centre + min_span / 2
    step = (size["width"] - 2 * size["pad"]) / (len(years) - 1)
    x_of = {year: round(size["pad"] + i * step, 1) for i, year in enumerate(years)}

    def y_of(value):
        share = (value - low) / (high - low)
        return round(size["bottom"] - share * (size["bottom"] - size["top"]), 1)

    def points(data):
        if len(data) < 2:
            return ""
        return " ".join(f"{x_of[y]},{y_of(v)}" for y, v in sorted(data.items()))

    result.update(
        has_chart=True,
        budget_points=points(budget),
        paid_points=points(paid),
        budget_values=(
            [{"year": y, "score": v, "x": x_of[y], "y": y_of(v)} for y, v in sorted(budget.items())]
            if len(budget) >= 2 else []
        ),
        last_x=x_of[last_year],
        last_y=y_of(series[last_year]),
        years=[{"year": y, "x": x_of[y]} for y in years],
    )
    return result


def _label(budget, paid):
    parts = []
    for title, data in (("бюджет", budget), ("платное", paid)):
        if data:
            values = ", ".join(f"{y} — {v}" for y, v in sorted(data.items()))
            parts.append(f"{title}: {values}")
    return "Проходной балл, " + "; ".join(parts) if parts else ""


# ---------- Год проходных для подвала (docs/redesign-v5/PROMPT.md, 6.1) ----------

LATEST_YEAR_KEY = "scores:latest_year"
LATEST_YEAR_TTL = 60 * 60   # час: год меняется раз в приёмную кампанию
LATEST_YEAR_DEFAULT = 2025  # проходных в базе нет


def latest_year():
    """Последний год проходных в базе: «Проходные баллы с сайтов вузов, приём 2025» в подвале.
    Кэш на час, чтобы не считать на каждой странице; данных нет — LATEST_YEAR_DEFAULT."""
    year = cache.get(LATEST_YEAR_KEY)
    if year is None:
        year = PassingScore.objects.aggregate(year=Max("year"))["year"] or LATEST_YEAR_DEFAULT
        cache.set(LATEST_YEAR_KEY, year, LATEST_YEAR_TTL)
    return year


def cached_latest_year():
    """Год для подвала без запроса к базе: из кэша latest_year, нет в кэше — LATEST_YEAR_DEFAULT.
    Для ответов, которые не должны трогать базу (вход недоступен, apps.accounts.login_throttle)."""
    year = cache.get(LATEST_YEAR_KEY)
    return LATEST_YEAR_DEFAULT if year is None else year
