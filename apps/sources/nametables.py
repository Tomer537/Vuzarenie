"""Таблицы баллов без кодов направлений (МГУ: msu.ru/entrance/pr-b-2025.php). Без ИИ.

    Факультет | Специальность, направление подготовки | [Макс. кол-во баллов] | Проходной балл
    Механико-математический факультет | МАТЕМАТИКА | 322/400

Конкурс у МГУ — программа на факультете. Кода направления в таблице нет, его ищем:
  1. в других таблицах вуза, где та же программа стоит рядом с кодом (МГУ: стоимость обучения —
     «"Фундаментальные математика и механика" (01.05.01) | … | МАТЕМАТИКА»);
  2. в справочнике направлений по названию («ИСТОРИЯ (ГРУППА ОБРАЗОВАТЕЛЬНЫХ ПРОГРАММ)» → «История»,
     «"БИОФИЗИКА" (ФУНДАМЕНТАЛЬНАЯ И ПРИКЛАДНАЯ БИОЛОГИЯ)» → направление в скобках).
Не нашли однозначно — строку не загружаем и говорим об этом.

Здесь нет Django: справочник направлений передаётся словарём.
"""
import re

from .scoretables import DIRECTION

YEAR = re.compile(r"(?<!\d)(20[1-3]\d)(?!\d)")
FACULTY = re.compile(r"^факультет|подразделени|институт", re.IGNORECASE)
NAME = re.compile(r"специальност|направлени|программ|^название", re.IGNORECASE)
SCORE = re.compile(r"проходн", re.IGNORECASE)
BRANCH = re.compile(r"^филиал", re.IGNORECASE)
ABBREVIATIONS = ("МГУ", "ИКТ", "СНГ", "РФ")


def key(text):
    text = (text or "").lower().replace("ё", "е")
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", text)).strip()


def nice(text):
    """«ФИЗИКА ЧАСТИЦ … С ФИЛИАЛОМ МГУ» → «Физика частиц … с филиалом МГУ»: заглавные — только как у вуза."""
    text = re.sub(r"\s+", " ", (text or "").strip())
    if text != text.upper():
        return text
    result = text.lower()
    first = re.search(r"\w", result)
    if first:  # «"Биоинженерия…"» — заглавная у первой буквы, а не у кавычки
        result = result[:first.start()] + result[first.start()].upper() + result[first.start() + 1:]
    for word in ABBREVIATIONS:
        result = re.sub(rf"\b{word.lower()}\b", word, result)
    return result


def score_table(rows, title="", url=""):
    """→ {"year", "rows": [{"faculty", "name", "score"}]} или None, если это не такая таблица."""
    if not rows:
        return None
    header = [c.strip() for c in rows[0]]
    faculty = next((i for i, c in enumerate(header) if FACULTY.search(c)), None)
    name = next((i for i, c in enumerate(header) if NAME.search(c) and i != faculty), None)
    score = next((i for i, c in enumerate(header) if SCORE.search(c)), None)
    if None in (faculty, name, score) or any(DIRECTION.search(" ".join(r)) for r in rows[1:6]):
        return None
    years = set(YEAR.findall(title)) or set(YEAR.findall(url))
    found = []
    for row in rows[1:]:
        if len(row) <= max(faculty, name, score) or BRANCH.search(row[faculty].strip()):
            continue
        match = re.match(r"\s*(\d{2,3})\b", row[score])
        if not match or not row[name].strip():
            continue
        found.append({"faculty": nice(row[faculty]), "name": nice(row[name]), "score": int(match.group(1))})
    return {"year": int(years.pop()) if len(years) == 1 else None, "rows": found}


def code_index(tables):
    """Таблицы вуза [(заголовок, строки)] → {(факультет, программа): {коды}, ("", программа): {коды}}.
    Берутся строки, где в одной ячейке код направления, а в другой — название программы."""
    index = {}
    for title, rows in tables:
        header = [c.strip() for c in rows[0]] if rows else []
        name_col = next((i for i, c in enumerate(header) if re.search(r"^название|программ", c, re.IGNORECASE)), None)
        form_col = next((i for i, c in enumerate(header) if re.search(r"форма", c, re.IGNORECASE)), None)
        if name_col is None:
            continue
        for row in rows[1:]:
            codes = [m for cell in row for m in DIRECTION.findall(cell)]
            if len(set(codes)) != 1 or name_col >= len(row) or codes[0][3:5] not in ("03", "05"):
                continue
            if re.search(r"втор\w*\s+высш", " ".join(row), re.IGNORECASE):
                continue
            form = key(row[form_col]) if form_col is not None and form_col < len(row) else "очная"
            name = key(row[name_col])
            for faculty in (key(title), ""):
                index.setdefault((faculty, name, form), set()).add(codes[0])
    return index


def find_code(faculty, name, index, directions, form="очная"):
    """Код направления для программы факультета или None. directions — {код: название}."""
    for found in (index.get((key(faculty), key(name), key(form))), index.get(("", key(name), key(form)))):
        if found and len(found) == 1:
            return next(iter(found))
    by_name = {}
    for code, title in directions.items():
        if code[3:5] in ("03", "05"):
            by_name.setdefault(key(title), set()).add(code)
    candidates = [re.sub(r"\(\s*групп\w*[^)]*\)", "", name)]  # «История (группа образовательных программ)»
    candidates += re.findall(r"\(([^)]+)\)", name)  # направление в скобках
    for text in candidates:
        found = by_name.get(key(text))
        if found and len(found) == 1:
            return next(iter(found))
    return None
