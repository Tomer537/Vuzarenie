"""Таблицы с конкурсными группами (МФТИ, pk.mipt.ru). Без ИИ: по шапке и строкам-разделам.

У МФТИ конкурс — «конкурсная группа»: направление + группа («01.03.02 · Прикладная математика и информатика»,
ФПМИ). Внутри группы — несколько образовательных программ из /sveden/. Таблицы устроены одинаково:

    Физтех-школа | Конкурсная группа | … | Проходной балл         ← шапка (может быть в 2–3 строки)
    01.03.02 Прикладная математика и информатика (во всю ширину)  ← строка-раздел: направление
    ФПМИ | Прикладная математика и информатика | … | 310         ← строка группы

Бывают и разделы-факультеты («Физтех-школа радиотехники и компьютерных технологий (ФРКТ)») и колонка
«Образовательные программы» — из неё видно, какие программы /sveden/ входят в группу.

Здесь нет Django: на вход строки таблицы (tables.find_tables), на выход словари.
"""
import re

from .scoretables import DIRECTION

YEAR = re.compile(r"(?<!\d)(20[1-3]\d)(?!\d)")  # и в адресах: …/2025_statistics/…

GROUP = re.compile(r"конкурсн\w*\s+групп", re.IGNORECASE)
PROGRAM = re.compile(r"образовательн\w*\s+программ", re.IGNORECASE)
# Шапка таблицы: у МФТИ «Конкурсная группа», у ВШЭ «Образовательная программа» или
# «Направление подготовки (специальность) / образовательная программа» — там конкурс и есть программа
HEADER = re.compile(rf"{GROUP.pattern}|{PROGRAM.pattern}", re.IGNORECASE)
FORM = re.compile(r"^(очно-заочная|заочная|очная)\s+форма", re.IGNORECASE)
ROLES = [  # порядок важен: первая подошедшая роль
    ("group", GROUP),
    ("program", PROGRAM),
    ("exams", re.compile(r"^(?:состав\s+)?вступительн\w*\s+испытани", re.IGNORECASE)),
    ("priority", re.compile(r"^приоритет", re.IGNORECASE)),
    ("min_score", re.compile(r"^минимальн\w*\s+балл", re.IGNORECASE)),
    ("kind", re.compile(r"вид\s+(?:конкурса|мест)", re.IGNORECASE)),
    ("faculty", re.compile(r"физтех-школ|подразделени|факультет|институт|^школа", re.IGNORECASE)),
    ("score", re.compile(r"проходн", re.IGNORECASE)),
    # «Средний балл по 300-балльной шкале» — сумма; «на 1 предмет» и «ИД» — не то
    ("avg", re.compile(r"(?:средн\w*|ср\.)\s+балл\w*\s+по\s+\d{3}", re.IGNORECASE)),
    ("places", re.compile(r"контрольн\w*\s+цифр|^платные\s+места$|^бюджетные\s+места|"
                          r"^места\s+для\s+поступающих\s+по\s+договор", re.IGNORECASE)),
]
PAID = re.compile(r"контракт|платн|договор", re.IGNORECASE)
# Строки «Вид конкурса», по которым считаем проходной: общий конкурс, а не квоты
MAIN_KIND = re.compile(r"основн\w*\s+мест|общ\w*\s+конкурс", re.IGNORECASE)
FACULTY_SHORT = re.compile(r"\(([А-ЯЁA-Z][А-ЯЁA-Z ]{1,15})\)")


def clean_group(name):
    """«Computer Science for foreign citizens (для иностранных граждан)» → без пометки в скобках на конце:
    в разных таблицах одну группу подписывают то с ней, то без."""
    name = re.sub(r"\s+", " ", name or "").replace(" ,", ",")
    # ВШЭ: «… (полностью платная программа)», «… (реализуется на английском языке)» — пометки, не название
    for _ in range(2):
        name = re.sub(r"\s*\(\s*(?:для|только|полностью|реализуется)[^)]*\)\s*$", "", name).strip()
    return name


def key(name):
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", clean_group(name).lower().replace("ё", "е"))).strip()


def parse(rows, title="", url=""):
    """Строки таблицы → {"year", "rows": [...], "problems": [...]} или None, если в шапке нет «Конкурсная группа».

    Строка результата: {"direction", "faculty", "faculty_name", "group", "program", "exams",
                        "values": {(kind, place_type): число}}.
    Год — из заголовка, шапки или адреса страницы (…/2025_statistics/…). Нет нигде — year=None."""
    if not any(HEADER.search(cell) for row in rows[:8] for cell in row):
        return None
    width = max((len(r) for r in rows), default=0)
    labels, header_block, roles = [""] * width, [], {}
    table_paid = bool(PAID.search(title))
    years = set(YEAR.findall(title))
    direction = faculty = faculty_name = form = ""
    found, problems = [], []

    in_header = False
    for row in rows:
        cells = [c.strip() for c in row] + [""] * (width - len(row))
        filled = [c for c in cells if c]
        if not filled:
            continue
        if any(HEADER.search(c) for c in cells) and not DIRECTION.search(" ".join(filled)):
            # строка шапки (шапка бывает в 2–3 строки)
            if not in_header:
                header_block = []
            in_header = True
            header_block.append(cells)
            labels = [" ".join(dict.fromkeys(h[i] for h in header_block if h[i])) for i in range(width)]
            roles = _roles(labels)
            years |= set(YEAR.findall(" ".join(labels)))
            continue
        in_header = False
        first_code = DIRECTION.search(cells[roles.get("group", 0)]) if roles else None
        if len(set(filled)) == 1 or (first_code and cells[0] == cells[roles["group"]]):
            # строка-раздел во всю ширину (или «01.03.01 Математика» в первых колонках и итоги по направлению)
            text = filled[0]
            code = DIRECTION.search(text)
            if code:
                direction = code.group(1)
            elif FORM.search(text):
                form = FORM.search(text).group(1).lower()
            elif FACULTY_SHORT.search(text) and re.search(r"школ|факультет|институт", text, re.IGNORECASE):
                faculty = FACULTY_SHORT.search(text).group(1).strip()
                faculty_name = re.sub(r"\s*\([^)]*\).*$", "", text).strip()
            elif re.search(r"бюджет", text, re.IGNORECASE) or PAID.search(text):
                # «Результаты приёма на бюджет» / «… на контракт» — над шапкой или посреди таблицы
                table_paid = bool(PAID.search(text))
            continue
        if "group" not in roles or not direction:
            continue
        group = cells[roles["group"]]
        if not group or group.lower().startswith("итого"):
            continue
        if "kind" in roles and not MAIN_KIND.search(cells[roles["kind"]]):
            continue
        values = {}
        for index, value_key in _value_columns(roles, labels, table_paid):
            value = _number(cells[index], value_key[0])
            if value is not None:
                values.setdefault(value_key, value)
        found.append({
            "direction": direction,
            "faculty": (cells[roles["faculty"]] if "faculty" in roles else faculty).split(",")[0].strip(),
            "faculty_name": "" if "faculty" in roles else faculty_name,
            "group": clean_group(group),
            "program": cells[roles["program"]] if "program" in roles else "",
            "exams": cells[roles["exams"]] if "exams" in roles else "",
            "min_score": _number(cells[roles["min_score"]], "score") if "min_score" in roles else None,
            "form": form,
            "values": values,
        })
    if not years:
        years = set(YEAR.findall(url))
    year = int(years.pop()) if len(years) == 1 else None
    if year is None and any(r["values"] for r in found):
        problems.append("нет года ни в заголовке, ни в шапке, ни в адресе страницы — баллы не загружаются")
    return {"year": year, "rows": found, "problems": problems}


def _roles(labels):
    roles = {}
    for index, label in enumerate(labels):
        for role, pattern in ROLES:
            if pattern.search(label) and (role not in roles or role in ("score", "avg", "places")):
                if role in ("score", "avg", "places"):
                    roles.setdefault(f"{role}#{index}", index)
                else:
                    roles.setdefault(role, index)
                break
    if "group" not in roles and "program" in roles:  # ВШЭ: конкурс — сама образовательная программа
        roles["group"] = roles["program"]
    return roles


def _value_columns(roles, labels, table_paid):
    """→ [(номер колонки, (что, бюджет или платное))]. Первая колонка каждого вида на бюджет и на платное."""
    result, seen = [], set()
    for name, index in sorted(roles.items(), key=lambda kv: kv[1]):
        if "#" not in name:
            continue
        role = name.split("#")[0]
        paid = table_paid or bool(PAID.search(labels[index]))
        if role == "places" and re.search(r"платн", labels[index], re.IGNORECASE):
            paid = True
        place_type = "paid" if paid else "budget"
        if (role, place_type) in seen:
            continue
        seen.add((role, place_type))
        result.append((index, (role, place_type)))
    return result


def _number(text, role):
    text = text.replace("\xa0", " ").replace(" ", "").rstrip("*")
    if role == "avg":
        try:
            value = float(text.replace(",", "."))
        except ValueError:
            return None
        return round(value, 2) if 0 < value <= 500 else None
    if not text.isdigit():
        return None
    value = int(text)
    if role == "score":
        return value if 0 < value <= 500 else None
    return value if value < 100_000 else None
