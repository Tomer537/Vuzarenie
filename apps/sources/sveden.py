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


# Свой код программы в начале названия: СПбГУ — «(СВ.5011.*) Физика»
OWN_CODE = re.compile(r"^\s*\(?\s*([A-ZА-ЯЁ]{1,5}\.\d{3,6}(?:\.[\d*]+)*)\s*\)?\s+(.+)$")


def split_own_code(name):
    """«(СВ.5011.*) Физика» → ("СВ.5011.*", "Физика"); без кода в начале → ("", name)."""
    match = OWN_CODE.match(name or "")
    return (match.group(1), match.group(2).strip()) if match else ("", name or "")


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
    name_code, name = split_own_code(_text(op.find(attrs={"itemprop": "eduProf"})))
    direction_name = _text(op.find(attrs={"itemprop": "eduName"}))
    return {
        "direction": direction,
        "direction_name": direction_name,
        "code": own[0] if own else (name_code or direction),
        "name": name or direction_name,
        "department": department,
        "form": _text(op.find(attrs={"itemprop": "eduForm"})),
        "duration": _text(op.find(attrs={"itemprop": "learningTerm"})),
        "plan_url": plan.get("href", "") if plan is not None else "",
    }


# ---------- результаты приёма ----------

# Колонки таблицы «Информация о результатах приёма» по порядку стандарта, если вуз не разметил ячейки
ADMISSION_COLUMNS = ["direction", "level", "form", "federal", "regional", "local", "paid", "avg"]
ADMISSION_ITEMPROPS = {
    "eduCode": "direction", "eduLevel": "level", "eduForm": "form", "numberBF": "federal",
    "numberBR": "regional", "numberBM": "local", "numberP": "paid", "score": "avg",
}


def admission_results(html):
    """«Информация о результатах приёма»: сколько зачислено на бюджет и платное и средний балл.
    → [{"direction", "direction_name", "level", "form", "federal", "regional", "local", "paid",
        "avg", "avg_budget", "avg_paid"}, …] — только бакалавриат, специалитет, магистратура.

    avg — как написал вуз («296,07/260,52»: бюджет/платное). Вузы пишут его по-разному: сумму баллов
    или средний балл за один экзамен, поэтому сравнивать числа разных вузов можно только посмотрев на них.
    """
    rows = []
    for piece in embedded_html(html):
        for row in piece.find_all(attrs={"itemprop": "eduPriem"}):  # размечены ячейки
            values = {}
            for cell in row.find_all(attrs={"itemprop": True}):
                key = ADMISSION_ITEMPROPS.get(cell["itemprop"])
                if key and key not in values:
                    values[key] = _text(cell)
            if "eduName" not in values and row.find(attrs={"itemprop": "eduName"}):
                values["direction"] = f"{values.get('direction', '')} {_text(row.find(attrs={'itemprop': 'eduName'}))}"
            rows.append(values)
        for table in piece.find_all(attrs={"itemprop": "eduPriemEl"}):  # таблица целиком (Бауманка)
            if table.name != "table":
                table = table.find("table")
            if table is None:
                continue
            for tr in table.find_all("tr"):
                cells = [_text(c) for c in tr.find_all(["td", "th"], recursive=False)]
                if len(cells) >= len(ADMISSION_COLUMNS) and DIRECTION.match(cells[0]):
                    rows.append(dict(zip(ADMISSION_COLUMNS, cells)))
    result = []
    for values in rows:
        match = re.match(r"(\d{2}\.\d{2}\.\d{2})\s*(.*)", values.get("direction", ""))
        if not match or match.group(1)[3:5] not in ("03", "04", "05"):
            continue
        budget, paid = _split_avg(values.get("avg", ""))
        result.append({
            "direction": match.group(1), "direction_name": match.group(2),
            **{k: values.get(k, "") for k in ("level", "form", "federal", "regional", "local", "paid", "avg")},
            "avg_budget": budget, "avg_paid": paid,
        })
    return result


def _split_avg(text):
    """«296,07/260,52» → ("296.07", "260.52"); «0/225,3» → ("", "225.3"): 0 — значит, зачисленных не было."""
    parts = [p.strip().replace(",", ".") for p in text.split("/")]
    numbers = [p if re.fullmatch(r"\d+(?:\.\d+)?", p) and float(p) > 0 else "" for p in parts]
    return (numbers + ["", ""])[:2] if len(parts) == 2 else ((numbers[0] if numbers else ""), "")


# ---------- документы ----------

def documents(html, base_url=""):
    """Ссылки на документы раздела: всё, у чего itemprop кончается на El, DocLink, а также
    трудоустройство выпускников. → [{"kind": itemprop, "title", "url"}, …]"""
    from urllib.parse import urljoin

    found, seen = [], set()
    for piece in embedded_html(html):
        for element in piece.find_all(attrs={"itemprop": re.compile(r"(El|DocLink|GraduateJob)$")}):
            if element.name == "table":
                continue
            links = [element] if element.name == "a" else element.find_all("a", href=True)
            for a in links:
                url = urljoin(base_url, a.get("href", ""))
                if url and url not in seen:
                    seen.add(url)
                    found.append({"kind": element["itemprop"], "title": _text(a) or _text(element), "url": url})
    return found


# ---------- программы бакалавриата и специалитета с пометками ----------

ADAPTED_SUFFIX = "-Ц"  # кафедра «ИУ7-Ц» у Бауманки — программы с пометкой «(адаптационный план)»


def undergraduate_tracks(rows):
    """Строки education_programs → только бакалавриат и специалитет, с пометками.
    department — кафедра без «-Ц», faculty — буквы кафедры («ИБМ3» → «ИБМ»): по ним ищется конкурс."""
    result = []
    for row in rows:
        if row["direction"][3:5] not in ("03", "05"):  # СПО, магистратура, аспирантура — не наш приём
            continue
        department = row["department"]
        adapted = department.endswith(ADAPTED_SUFFIX) or "адаптационн" in f"{row['name']} {row['section']}".lower()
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
