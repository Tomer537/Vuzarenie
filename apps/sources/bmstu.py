"""МГТУ им. Н. Э. Баумана: страница «Проходные баллы прошлых лет».

Сайт на Next.js: таблицы в HTML нет, она лежит JSON-ом в <script id="__NEXT_DATA__">.
Там же шапка (последний год, сколько лет, колонки года) и легенда знаков.

Строка: «10.05.01 Компьютерная безопасность», «ИУ8», дальше по 3 ячейки на год, от свежего года:
ОК — проходной на бюджет по основному конкурсу (сумма ЕГЭ и индивидуальных достижений),
средний балл поступивших на бюджет, ПО — проходной на платное.
Вместо кафедры может стоять факультет («27.03.05 Инноватика» — «ИБМ»): конкурс общий на факультет.

Знаки из легенды на странице:
  *    проходной по общему конкурсу не сформировался: все бюджетные места заняли льготники
  -    проходной на платное не сформировался: заняты не все платные места
  нет  мест по направлению не было
  н/д  нет данных
Всё остальное (например, «—», которого в легенде нет) не толкуем: значения нет, а в предупреждениях
видно, что там стояло.

Здесь нет Django: на вход текст страницы, на выход словари.
"""
import json
import re
from decimal import Decimal, InvalidOperation

from bs4 import BeautifulSoup

POINTS_URL = "https://bmstu.ru/bachelor/previous_points"
EDUCATION_URL = "https://bmstu.ru/sveden/education/"
# Колонки одного года. Если вуз поменяет таблицу — парсер остановится, а не перепутает колонки
STATISTICS = ["ОК", "Средний балл", "ПО"]

DIRECTION = re.compile(r"^(\d{2}\.\d{2}\.\d{2})\s+(.+)$")


class PageError(Exception):
    """Страница не та или вуз поменял её устройство."""


def parse_points(html):
    """→ {"years": [2026, 2025, …], "competitions": [...], "warnings": [...]}

    competition: {"direction": "10.05.01", "direction_name": …, "department": "ИУ8",
                  "scores": {2026: {"budget": 290, "budget_mark": "", "avg": Decimal("294"),
                                    "paid": 183, "paid_mark": ""}, …}}
    Знак вместо балла → балл None, а в *_mark — код (как PassingScore.Mark): benefit, not_filled, no_places.
    """
    block = _points_block(html)
    thead = block.get("thead") or {}
    if thead.get("statistics") != STATISTICS:
        raise PageError(f"колонки года {thead.get('statistics')}, а парсер знает {STATISTICS}")
    try:
        last_year, count = int(thead["lastYear"]), int(thead["countYears"])
    except (KeyError, TypeError, ValueError):
        raise PageError("в шапке нет lastYear / countYears")
    years = [last_year - i for i in range(count)]

    competitions, warnings = [], []
    for n, raw in enumerate(block.get("content") or [], start=1):
        if not isinstance(raw, list) or len(raw) != 2 + 3 * count:
            raise PageError(f"строка {n}: ждали {2 + 3 * count} ячеек, а там {raw!r}")
        match = DIRECTION.match((raw[0] or "").strip())
        department = (raw[1] or "").strip()
        if not match or not department:
            warnings.append(f"строка {n}: не понял направление или кафедру: {raw[:2]}")
            continue
        where = f"{match.group(1)} {department}"
        scores = {}
        for i, year in enumerate(years):
            budget, avg, paid = raw[2 + 3 * i: 5 + 3 * i]
            budget, budget_mark = _score(budget, "budget", f"{where}, {year}, ОК", warnings)
            paid, paid_mark = _score(paid, "paid", f"{where}, {year}, ПО", warnings)
            scores[year] = {
                "budget": budget, "budget_mark": budget_mark,
                "avg": _avg(avg, f"{where}, {year}, средний", warnings),
                "paid": paid, "paid_mark": paid_mark,
            }
        competitions.append({
            "direction": match.group(1), "direction_name": match.group(2).strip(),
            "department": department, "scores": scores,
        })
    if not competitions:
        raise PageError("в таблице ни одной строки")
    return {"years": years, "competitions": competitions, "warnings": warnings}


def _points_block(html):
    """Блок таблицы баллов из __NEXT_DATA__. Ищем по типу (oldPoints), а не по номеру блока:
    номер (UB-380) может смениться при правке страницы."""
    script = BeautifulSoup(html, "html.parser").find("script", id="__NEXT_DATA__")
    if script is None or not script.string:
        raise PageError("на странице нет __NEXT_DATA__ — это точно страница проходных баллов bmstu.ru?")
    try:
        data = json.loads(script.string)
    except ValueError as e:
        raise PageError(f"битый JSON: {e}")
    blocks = (
        data.get("props", {}).get("initialState", {}).get("typical", {})
        .get("data", {}).get("universalBlock", {})
    )
    found = [b for b in blocks.values() if (b.get("properties") or {}).get("sub_type") == "oldPoints"]
    if len(found) != 1:
        raise PageError(f"таблиц проходных баллов на странице {len(found)}, а нужна одна")
    return found[0]


def _score(value, kind, where, warnings):
    """→ (балл или None, знак)."""
    value = (value or "").strip().lower()
    if value.isdigit():
        return int(value), ""
    if value in ("", "н/д"):
        return None, ""
    if value == "нет":
        return None, "no_places"
    if value == "*" and kind == "budget":
        return None, "benefit"
    if value == "-" and kind == "paid":
        return None, "not_filled"
    warnings.append(f"{where}: «{value}» — нет в легенде, значения нет")
    return None, ""


def _avg(value, where, warnings):
    value = (value or "").strip().lower()
    if re.fullmatch(r"\d+(?:[.,]\d+)?", value):
        try:
            return Decimal(value.replace(",", ".")).quantize(Decimal("0.01"))
        except InvalidOperation:
            pass
    if value not in ("", "н/д", "нет", "*"):  # у «нет» и «*» среднего и не может быть
        warnings.append(f"{where}: «{value}» — нет в легенде, значения нет")
    return None


# ---------- программы (профили) из /sveden/education/ ----------

ADAPTED_SUFFIX = "-Ц"  # кафедра «ИУ7-Ц» у Бауманки — программы с пометкой «(адаптационный план)»


def tracks(sveden_rows):
    """Строки sveden.education_programs → программы бакалавриата и специалитета с пометками.
    department — кафедра без «-Ц», faculty — буквы кафедры («ИБМ3» → «ИБМ»): по ним ищется конкурс."""
    result = []
    for row in sveden_rows:
        if row["direction"][3:5] not in ("03", "05"):  # СПО, магистратура, аспирантура — не наш приём
            continue
        department = row["department"]
        adapted = department.endswith(ADAPTED_SUFFIX) or "адаптационный план" in row["name"].lower()
        department = department.removesuffix(ADAPTED_SUFFIX)
        result.append({
            **row,
            "department": department,
            "faculty": re.sub(r"\d.*$", "", department),
            "is_pilot": "пилот" in row["section"].lower(),
            "is_industry": "(отраслевая)" in row["name"].lower(),
            "is_adapted": adapted,
        })
    return result
