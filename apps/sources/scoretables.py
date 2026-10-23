"""Таблица со страницы вуза (из tables.find_tables) → баллы, места, цены. Без ИИ: по словам в шапке.

Что умеет понять (шапка может быть в несколько строк — tables.py раскладывает объединённые ячейки):
  год         «2025» в шапке колонки; нет — год из заголовка таблицы; нет и там — --year;
              нет нигде — колонку не трогаем и говорим об этом (год не придумываем);
  бюджет/платное  «платн», «договор», «ПО» (платная основа), «внебюджет» — платное; иначе бюджет.
              Если вся таблица про платное («Баллы поступивших на платную основу») — платное;
  что в колонке   проходной: «проходн», «мин», «ОК», «балл»; средний: «средн»; места: «мест»,
              «зачислен», «количеств»; цена: «стоимост», «цена», «руб»; «макс» — пропускаем;
  строки      код направления в ячейке («01.03.02 …» или «01.03.02»), кафедра — короткий код
              рядом («ИУ8», «ИБМ», «СМ10 г. Мытищи») или строка «кафедра ИУ9» под строкой направления.

Ячейки с текстом («н/д», «-», «*») не превращаются в числа: что они значат, у каждого вуза своё
(у Бауманки их разбирает parse_bmstu по легенде страницы).
"""
import re
from datetime import date
from decimal import Decimal, InvalidOperation

DIRECTION = re.compile(r"\b(\d{2}\.\d{2}\.\d{2})\b")
YEAR = re.compile(r"\b(20[1-3]\d)\b")
DEPARTMENT = re.compile(r"^(?:кафедр\w*|каф\.)?\s*([А-ЯЁA-Z]{1,6}\d{0,3}(?:-[А-ЯЁA-Z])?(?:\s+г\.\s*[А-ЯЁ][а-яё]+)?)\s*$")
SUB_DEPARTMENT = re.compile(r"^(?:кафедр\w*|каф\.)\s+(.+)$", re.IGNORECASE)
MAX_HEADER_ROWS = 6

KINDS = [  # порядок важен: «средний балл» — средний, а не проходной
    ("price", re.compile(r"стоимост|цена|руб", re.I)),
    ("avg", re.compile(r"средн|\bср\b", re.I)),
    ("max", re.compile(r"макс", re.I)),
    ("places", re.compile(r"мест|зачислен|количеств|кол-во|\bкцп\b", re.I)),
    ("score", re.compile(r"проходн|\bмин|\bОК\b|\bПО\b|балл|бюджет|платн", re.I)),
]
PAID = re.compile(r"платн|договор|внебюджет|коммерч|\bПО\b")
PAID_TITLE = re.compile(r"платн|договор|внебюджет|коммерч", re.I)
BUDGET = re.compile(r"бюджет(?!н\w*\s+основ\w*\s+платн)", re.I)


def last_campaign_year(day=None):
    """Год последней законченной приёмной кампании: зачисление заканчивается в августе."""
    day = day or date.today()
    return day.year if day.month >= 9 else day.year - 1


def interpret(rows, title="", year=None):
    """→ {"columns": [{"index", "label", "year", "place_type", "kind", "year_from"}],
          "records": [{"direction", "department", "year", "place_type", "kind", "value"}],
          "problems": [текст], "is_scores": таблица про баллы/места/цены}"""
    header = []
    for row in rows[:MAX_HEADER_ROWS]:
        if any(DIRECTION.search(cell) for cell in row):
            break
        header.append(row)
    body = rows[len(header):]
    width = max((len(r) for r in rows), default=0)
    title_years = set(YEAR.findall(title))
    title_year = int(title_years.pop()) if len(title_years) == 1 else None
    title_paid = bool(PAID_TITLE.search(title))

    columns, problems, no_year = [], [], []
    for index in range(width):
        label = " ".join(dict.fromkeys(h[index] for h in header if index < len(h) and h[index])).strip()
        kind = next((name for name, pattern in KINDS if pattern.search(label)), None)
        if kind is None or kind == "max":
            continue
        years = set(YEAR.findall(label))
        if len(years) == 1:
            col_year, year_from = int(years.pop()), "шапка"
        elif len(years) > 1:
            problems.append(f"колонка «{label}»: несколько лет — пропускаю")
            continue
        elif kind == "price":
            col_year, year_from = None, ""  # цена — нынешняя, год ей не нужен
        elif title_year:
            col_year, year_from = title_year, "заголовок таблицы"
        elif year:
            col_year, year_from = year, "--year"
        else:
            no_year.append(label)
            continue
        if col_year and col_year > date.today().year:
            problems.append(f"колонка «{label}»: год {col_year} ещё не наступил — пропускаю")
            continue
        paid = bool(PAID.search(label)) or (title_paid and not BUDGET.search(label))
        columns.append({
            "index": index, "label": label, "year": col_year, "year_from": year_from,
            "place_type": "paid" if paid else "budget", "kind": kind,
        })
    if no_year:
        problems.append(f"в таблице нет года (колонки: {', '.join(no_year[:4])}) — не загружаю. "
                        f"Если год известен, запустите с --year ГОД")

    records, current = [], None
    for row in body:
        direction, department = _row_key(row, current)
        if direction is None:
            continue
        code_cell = _first_code_cell(row)
        # «15.05.02 Робототехника …» — название направления рядом с кодом (пригодится, если его нет в справочнике)
        name = DIRECTION.sub("", row[code_cell]).strip(" -–—") if code_cell is not None else ""
        if department == "" and _first_code_cell(row) is not None:
            current = direction  # строка направления: под ней могут идти «кафедра …»
        for column in columns:
            if column["index"] >= len(row):
                continue
            value = _value(row[column["index"]], column["kind"])
            if value is not None:
                records.append({"direction": direction, "direction_name": name, "department": department,
                                "year": column["year"],
                                "place_type": column["place_type"], "kind": column["kind"], "value": value})
    return {"columns": columns, "records": records, "problems": problems, "is_scores": bool(columns)}


def _first_code_cell(row):
    for i, cell in enumerate(row[:3]):
        if DIRECTION.search(cell):
            return i
    return None


def _row_key(row, current):
    """→ (код направления, кафедра или "") для строки, или (None, None), если строка не про направление."""
    i = _first_code_cell(row)
    if i is not None:
        direction = DIRECTION.search(row[i]).group(1)
        department = ""
        for cell in row[i + 1:i + 3]:
            match = DEPARTMENT.match(cell.strip())
            if match and not cell.strip().isdigit():
                department = match.group(1).strip()
                break
        return direction, department
    sub = SUB_DEPARTMENT.match(row[0].strip()) if row else None
    if sub and current:
        return current, sub.group(1).strip()
    return None, None


def _value(text, kind):
    text = text.replace("\xa0", " ").strip()
    if kind == "price":
        digits = re.sub(r"[\s₽]|руб\.?", "", text)
        return int(digits) if digits.isdigit() and int(digits) >= 1000 else None
    if kind == "avg":
        try:
            number = Decimal(text.replace(",", "."))
        except InvalidOperation:
            return None
        # Средний балл на один предмет (МИФИ 2025: «97,41», ИТМО) рядом с проходной суммой путает — берём только
        # среднюю сумму баллов
        return number.quantize(Decimal("0.01")) if 100 < number <= 500 else None
    if not text.isdigit():
        return None
    number = int(text)
    if kind == "score":
        return number if 0 < number <= 500 else None
    return number if number < 100_000 else None  # места
