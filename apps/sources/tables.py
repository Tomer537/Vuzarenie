"""Любые таблицы со страницы → строки. Для страниц, у которых нет стандарта (проходные баллы, конкурсы).

Два места, где сайты держат таблицы:
  - обычный <table>: объединённые ячейки (rowspan/colspan) раскладываем, чтобы у каждой строки
    было одинаковое число колонок и значение стояло под своим заголовком;
  - JSON внутри страницы (Next.js, <script id="__NEXT_DATA__">): список списков строк —
    так Бауманка отдаёт проходные баллы.
Что значат колонки, здесь не угадываем: это решает человек, глядя на CSV.
"""
import json
import re

from bs4 import BeautifulSoup

from .sveden import embedded_html

DIRECTION = re.compile(r"\b\d{2}\.0[345]\.\d{2}\b")
MIN_JSON_ROWS = 3


def find_tables(html):
    """→ [{"title": заголовок или подпись, "rows": [[ячейки]], "codes": сколько строк с кодом направления}, …]"""
    tables = []
    for piece in embedded_html(html):
        for table in piece.find_all("table"):
            if table.find("table"):  # таблица-обёртка: внутренние таблицы попадут сами
                continue
            rows = _grid(table)
            if rows:
                tables.append(_table(_title(table), rows))
    tables += _json_tables(html)
    return tables


def _table(title, rows):
    codes = sum(1 for row in rows if any(DIRECTION.search(cell) for cell in row))
    return {"title": title, "rows": rows, "codes": codes}


def _clean(text):
    return re.sub(r"\s+", " ", text.replace("\xad", "")).strip()


def _title(table):
    title = _plain_title(table)
    # Таблица на вкладке года (МИФИ: <div id="2025"> … <table>): год только в разметке вкладки
    if not re.search(r"(?<!\d)20[1-3]\d(?!\d)", title):
        for parent in table.parents:
            for attr in ("id", "data-year", "data-tab", "aria-labelledby"):
                value = parent.get(attr) if hasattr(parent, "get") else None
                match = re.fullmatch(r"\D{0,12}(20[1-3]\d)\D{0,12}", str(value or ""))
                if match:
                    return f"{title} ({match.group(1)})".strip()
    return title


def _plain_title(table):
    caption = table.find("caption")
    if caption is not None:
        return _clean(caption.get_text(" "))
    # Ближайший заголовок с текстом: страницы из Word (МФТИ) полны пустых <b> и <p> со служебной разметкой
    for heading in table.find_all_previous(["h1", "h2", "h3", "h4", "h5", "p", "strong", "b"], limit=6):
        text = _clean(heading.get_text(" "))
        if text:
            return text[:200]
    return ""


def _span(cell, name):
    try:
        return max(1, min(int(cell.get(name, 1)), 100))
    except ValueError:
        return 1


def _grid(table):
    """Строки таблицы с разложенными rowspan/colspan."""
    grid, pending = [], {}  # pending: колонка → (сколько строк ещё занята, текст)
    for tr in table.find_all("tr"):
        if tr.find_parent("table") is not table:
            continue
        row, col = [], 0
        cells = tr.find_all(["td", "th"], recursive=False)
        for cell in cells:
            while col in pending:
                col = _take(pending, col, row)
            text = _clean(cell.get_text(" "))
            rowspan, colspan = _span(cell, "rowspan"), _span(cell, "colspan")
            for _ in range(colspan):
                row.append(text)
                if rowspan > 1:
                    pending[col] = (rowspan - 1, text)
                col += 1
        while col in pending:
            col = _take(pending, col, row)
        if any(row):
            grid.append(row)
    width = max((len(r) for r in grid), default=0)
    return [r + [""] * (width - len(r)) for r in grid]


def _take(pending, col, row):
    left, text = pending[col]
    row.append(text)
    if left > 1:
        pending[col] = (left - 1, text)
    else:
        del pending[col]
    return col + 1


def _json_tables(html):
    script = BeautifulSoup(html, "html.parser").find("script", id="__NEXT_DATA__")
    if script is None or not script.string:
        return []
    found = []
    _walk(json.loads(script.string), "", found)
    return found


def _walk(obj, path, found, head=None):
    if isinstance(obj, dict):
        header = _json_header(obj.get("thead"))
        for key, value in obj.items():
            _walk(value, f"{path}.{key}" if path else key, found, header)
    elif isinstance(obj, list):
        rows = [r for r in obj if isinstance(r, list)]
        if len(rows) >= MIN_JSON_ROWS and len(rows) == len(obj) and all(
            all(c is None or isinstance(c, (str, int, float)) for c in r) for r in rows
        ):
            body = [["" if c is None else _clean(str(c)) for c in r] for r in rows]
            width = max(len(r) for r in body)
            # Шапка без названий первых колонок короче таблицы — значения годов относятся к правым колонкам
            header = [[""] * (width - len(h)) + h for h in (head or []) if len(h) <= width]
            found.append(_table(f"JSON: {path}", header + body))
            return
        for index, value in enumerate(obj):
            _walk(value, f"{path}[{index}]", found)


def _json_header(thead):
    """Шапка таблицы, которую сайт держит рядом с ней в JSON. Бауманка (проходные баллы):
    {"fields": ["Направление", "Кафедра"], "lastYear": 2026, "countYears": 4, "statistics": ["ОК", "Средний балл", "ПО"]}
    → две строки шапки: годы и что в колонке — так у таблицы появляется год."""
    if not isinstance(thead, dict):
        return None
    fields = [_clean(BeautifulSoup(str(f), "html.parser").get_text(" ")) for f in thead.get("fields") or []]
    stats = [_clean(str(s)) for s in thead.get("statistics") or []]
    try:
        last, count = int(thead["lastYear"]), int(thead["countYears"])
    except (KeyError, TypeError, ValueError):
        return [fields + stats] if fields or stats else None
    years = [str(last - i) for i in range(count) for _ in stats]
    return [fields + years, fields + stats * count]
