"""Раздел «Сведения об образовательной организации» → «Образование» (/sveden/education/).

Раздел обязателен для всех вузов, а таблица программ размечена атрибутами itemprop
по требованиям Рособрнадзора: eduCode (код), eduName (направление), eduProf (профиль),
eduForm (форма), learningTerm (срок), educationPlan (учебный план). Поэтому разбор общий для всех вузов.
Колонку «Кафедра» стандарт не размечает (Бауманка ставит ей itemprop="eduLevel"),
поэтому её ищем по заголовку колонки.

Здесь нет Django: на вход текст страницы, на выход словари.
"""
import json
import re

from bs4 import BeautifulSoup

DIRECTION = re.compile(r"\d{2}\.\d{2}\.\d{2}")
SECTION = re.compile(r"Образовательные программы[^(]*")


def embedded_html(html):
    """Сама страница + HTML-куски, которые сайт держит в JSON (Next.js: <script id="__NEXT_DATA__">).
    Бауманка так и отдаёт /sveden/: таблицы лежат строками внутри JSON."""
    soup = BeautifulSoup(html, "html.parser")
    pieces = [soup]
    script = soup.find("script", id="__NEXT_DATA__")
    if script is not None and script.string:
        for text in _strings(json.loads(script.string)):
            if "itemprop" in text:
                pieces.append(BeautifulSoup(text, "html.parser"))
    return pieces


def _strings(obj):
    if isinstance(obj, dict):
        for value in obj.values():
            yield from _strings(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _strings(value)
    elif isinstance(obj, str):
        yield obj


def education_programs(html):
    """→ [{"section", "direction", "direction_name", "code", "name", "department", "form", "duration",
    "plan_url"}, …] по всем таблицам программ на странице.

    section — заголовок таблицы без «Образовательные программы …»: «пилотный проект»,
    «программы бакалавриата»… По нему видно, к какой части приёма относится программа.
    """
    rows = []
    for piece in embedded_html(html):
        for table in piece.find_all("table"):
            if table.find(attrs={"itemprop": "eduOp"}) is None:
                continue
            section = _section(table)
            department_column = _column(table, "Кафедра")
            for op in table.find_all(attrs={"itemprop": "eduOp"}):
                row = _program(op, department_column)
                if row:
                    rows.append({"section": section, **row})
    return rows


def _section(table):
    title = table.find_previous(string=SECTION)
    if title is None:
        return ""
    text = re.sub(r"\s+", " ", SECTION.search(title).group(0)).strip(" -–—")
    # «Образовательные программы высшего образования - программы бакалавриата» → «программы бакалавриата»
    return re.split(r"\s[-–—]\s", text, maxsplit=1)[-1].strip()


def _column(table, title):
    """Номер колонки по заголовку в первой строке таблицы (или None)."""
    header = table.find("tr")
    for index, cell in enumerate(header.find_all(["td", "th"], recursive=False) if header else []):
        if cell.get_text(" ", strip=True).startswith(title):
            return index
    return None


def _text(element):
    return re.sub(r"\s+", " ", element.get_text(" ", strip=True)) if element is not None else ""


def _program(op, department_column):
    codes = [_text(c) for c in op.find_all(attrs={"itemprop": "eduCode"})]
    direction = next((DIRECTION.match(c).group(0) for c in codes if DIRECTION.match(c)), "")
    if not direction:
        return None
    # Второй eduCode — код программы у вуза («09.03.04-01»); первый — код направления
    own = [c for c in codes if c != direction and not c.startswith(direction + " ")]
    cells = op.find_all("td", recursive=False)
    department = _text(cells[department_column]) if department_column is not None and department_column < len(cells) else ""
    plan = op.find(attrs={"itemprop": "educationPlan"})
    name = _text(op.find(attrs={"itemprop": "eduProf"}))
    direction_name = _text(op.find(attrs={"itemprop": "eduName"}))
    return {
        "direction": direction,
        "direction_name": direction_name,
        "code": own[0] if own else direction,
        "name": name or direction_name,
        "department": department,
        "form": _text(op.find(attrs={"itemprop": "eduForm"})),
        "duration": _text(op.find(attrs={"itemprop": "learningTerm"})),
        "plan_url": plan.get("href", "") if plan is not None else "",
    }
