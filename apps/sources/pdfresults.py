"""Таблицы приёма, которые вузы выкладывают в PDF. Без ИИ: по словам в шапке и по виду строк.

СПбГУ, например, публикует проходные баллы только так: priem_bac_spec_2025.pdf —
«Информация о результатах приема … в 2025 году»: по каждой программе минимальная сумма баллов
(только ЕГЭ и с индивидуальными достижениями), средняя сумма, зачислено и подано заявлений —
отдельно на бюджет и на платное.

Текст PDF (pypdf, обычный режим) идёт по строкам таблицы: код направления, название направления,
название программы (может переноситься на несколько строк), форма обучения и числа. Поэтому строка
таблицы — это текст от кода направления до строки, которая кончается формой обучения и числами.

Здесь нет Django: на вход текст страниц, на выход словари.
"""
import re
from decimal import Decimal, InvalidOperation

DIRECTION = re.compile(r"(?<![\d.])(\d{2}\.\d{2}\.\d{2})(?![\d.])")
FORM = r"очно-заочная|заочная|очная"
VALUE = r"\d+(?:[.,]\d+)?\*{0,3}|[—–-]\*{0,3}"
# «… Очная 269 279 276,33 243 253 255,50 55 1215 4 214» — конец строки таблицы
ROW_END = re.compile(rf"(?:^|\s)({FORM})\s+((?:(?:{VALUE})\s+)*(?:{VALUE}))\s*$", re.IGNORECASE)
YEAR = re.compile(r"\b(20[1-3]\d)\b")
TITLE = re.compile(r"результат\w*\s+при[её]ма", re.IGNORECASE)

# Колонки таблицы результатов: подпись каждой начинается с «Минимальная», «Средняя» или «Количество»
COLUMN_START = re.compile(r"(Минимальн\w*\s+сумм|Средн\w*\s+сумм|Средн\w*\s+балл|Проходн\w*\s+балл|Количеств\w*)",
                          re.IGNORECASE)
WITH_ACHIEVEMENTS = re.compile(r"индивидуальн\w*\s+достижени", re.IGNORECASE)
PAID_GROUP = re.compile(r"договор|платн", re.IGNORECASE)
BUDGET_GROUP = re.compile(r"бюджет", re.IGNORECASE)
# Сноска «* — … все бюджетные места заняты зачисленными без вступительных испытаний, в пределах особой квоты…»
BENEFIT_NOTE = re.compile(r"все\s+бюджетн\w*\s+мест\w*\s+занят|без\s+вступительн\w*\s+испытани|особ\w*\s+квот",
                          re.IGNORECASE)


def joined(lines):
    """Строки ячейки → одна строка. Перенос после дефиса — без пробела: «научно-\\nисследовательским»."""
    text = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        text = f"{text}{line}" if text.endswith("-") or not text else f"{text} {line}"
    return re.sub(r"\s+", " ", text).strip()


def normalize(text):
    """Для сравнения названий: без регистра, ё, кавычек, знаков и лишних пробелов."""
    text = (text or "").lower().replace("ё", "е").replace("ѐ", "е")
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", text)).strip()


def program_rows(text):
    """Текст таблицы → [{"direction", "text", "form", "values"}]. text — всё между кодом направления
    и формой обучения: название направления и программы вместе (разделить их помогает split_program)."""
    rows, buffer = [], None
    for line in text.splitlines():
        code = DIRECTION.match(line.strip())
        if code:  # строка таблицы начинается с кода направления
            line = line.strip()
            buffer = {"direction": code.group(1), "lines": [line[code.end():]]}
        elif buffer is not None:
            buffer["lines"].append(line)
        else:
            continue
        end = ROW_END.search(joined(buffer["lines"]))
        if end:
            body = joined(buffer["lines"])
            rows.append({
                "direction": buffer["direction"],
                "text": body[:end.start()].strip(" -–—"),
                "form": end.group(1).lower(),
                "values": end.group(2).split(),
            })
            buffer = None
    return rows


def split_program(text, direction_names=()):
    """«Прикладная математика и информатика Современное программирование» → «Современное программирование».
    В начале текста ищется название направления. Окончания слов могут отличаться: в старых таблицах
    «Фундаментальная математика и механика», в справочнике — «Фундаментальные …».
    Не нашлось → "" (не угадываем). Программа называется как направление — текст из двух одинаковых половин."""
    words = text.split()
    for name in sorted(direction_names, key=len, reverse=True):
        name_words = normalize(name).split()
        head = normalize(" ".join(words[:len(name_words) + 3])).split()[:len(name_words)]
        if name_words and len(head) == len(name_words) and all(_stem(a) == _stem(b) for a, b in zip(head, name_words)):
            # Сколько слов исходного текста занимает название (знаки препинания не считаются словами)
            taken = 0
            while taken < len(words) and len(normalize(" ".join(words[:taken]) or "").split()) < len(name_words):
                taken += 1
            rest = " ".join(words[taken:]).strip(" -–—,")
            if rest:
                return rest
    return ""


def _stem(word):
    return word[:max(4, len(word) - 3)] if len(word) > 4 else word


def results_table(pages):
    """Страницы PDF → {"year", "columns", "rows", "problems"} или None, если это не таблица результатов
    приёма по программам с баллами.

    columns — [{"kind": score|score_exams|avg|enrolled|applications, "place_type": budget|paid}] по порядку;
    rows — [{"direction", "text", "form", "values": {(kind, place_type): число или None}, "marks": {…}}].
    Проходной балл — минимальная сумма с индивидуальными достижениями (так же, как у Бауманки);
    без них — score_exams. Год — из заголовка («в 2025 году»)."""
    text = "\n".join(t for _, t in pages)
    first = pages[0][1] if pages else ""
    head = first[:DIRECTION.search(first).start()] if DIRECTION.search(first) else first
    if not TITLE.search(head) or not re.search(r"минимальн\w*\s+сумм|проходн", head, re.IGNORECASE):
        return None
    problems = []
    title = next((line for line in head.splitlines() if TITLE.search(line)), "")
    years = set(YEAR.findall(title))
    year = int(years.pop()) if len(years) == 1 else None
    if year is None:
        problems.append("в заголовке нет года — таблица не загружается")

    parts = COLUMN_START.split(head)[1:]
    labels = ["".join(pair) for pair in zip(parts[0::2], parts[1::2])]
    columns, seen = [], {}
    for label in labels:
        word = label.lower()
        if word.startswith("количеств"):
            kind = "applications" if "заявлен" in word else "enrolled" if "зачислен" in word else "other"
        elif word.startswith("средн"):
            kind = "avg"
        else:
            kind = "score" if WITH_ACHIEVEMENTS.search(label) or word.startswith("проходн") else "score_exams"
        # Блок колонок повторяется: первый раз — бюджет, второй — платное (так в шапке: «за счёт бюджета»,
        # потом «по договорам об образовании»)
        place_type = "paid" if seen.get(kind) else "budget"
        seen[kind] = seen.get(kind, 0) + 1
        columns.append({"kind": kind, "place_type": place_type, "label": re.sub(r"\s+", " ", label).strip()})
    if not any(c["kind"] == "score" for c in columns):
        return None
    if any(n > 2 for n in seen.values()):
        problems.append("колонки повторяются больше двух раз — непонятно, где бюджет и где платное")
        return {"year": year, "columns": columns, "rows": [], "problems": problems}
    if any(c["place_type"] == "paid" for c in columns) and not (PAID_GROUP.search(text) and BUDGET_GROUP.search(text)):
        problems.append("в таблице два блока колонок, но не написано, какой бюджет, а какой платное")

    notes = dict(re.findall(r"^\s*(\*{1,3})\s*[—–-]\s*(.+)$", text, re.MULTILINE))
    rows, skipped = [], 0
    # «Количество поданных заявлений» бывает объединённой ячейкой на несколько программ — тогда в строке
    # программы этих чисел нет, а остальные колонки на месте
    without_applications = [c for c in columns if c["kind"] != "applications"]
    for row in program_rows(text):
        if len(row["values"]) == len(columns):
            row_columns = columns
        elif len(row["values"]) == len(without_applications):
            row_columns = without_applications
        else:
            skipped += 1
            continue
        values, marks = {}, {}
        for column, raw in zip(row_columns, row["values"]):
            key = (column["kind"], column["place_type"])
            values[key] = _number(raw, column["kind"])
            stars = re.search(r"\*+$", raw)
            if values[key] is None and stars and BENEFIT_NOTE.search(notes.get(stars.group(0), "")) \
                    and column["place_type"] == "budget":
                marks[key] = "benefit"
        rows.append({**row, "values": values, "marks": marks})
    if skipped:
        problems.append(f"строк, где чисел не столько, сколько колонок: {skipped} — пропущены")
    return {"year": year, "columns": columns, "rows": rows, "problems": problems}


def _number(raw, kind):
    raw = raw.rstrip("*")
    if kind == "avg":
        try:
            value = Decimal(raw.replace(",", "."))
        except InvalidOperation:
            return None
        return value.quantize(Decimal("0.01")) if 0 < value <= 500 else None
    if not raw.isdigit():
        return None
    value = int(raw)
    if kind in ("score", "score_exams"):
        return value if 0 < value <= 500 else None
    return value


# ---------- «Информация о результатах приёма» из /sveden/ в PDF ----------

LEVELS = {"1": "бакалавриат", "2": "специалитет", "3": "магистратура"}
FORMS = {"1": "очная", "2": "очно-заочная", "3": "заочная"}
ADMISSION_ROW = re.compile(
    r"^(\d{2}\.\d{2}\.\d{2})\s+(.+?)\s+([1-5])\s+([1-3])\s+(\d+|[—–-])\s+(\d+|[—–-])\s+(\d+|[—–-])\s+(\d+|[—–-])\s+"
    r"(\d+(?:[.,]\d+)?|[—–-])\s*$")


# МФТИ: «1 01.03.01 Математика Базовое высшее образование …», ниже строки по формам: «Очная 15 0 0 2 289.60»
FORM_ROW = re.compile(rf"(?:^|\s)({FORM})\s+(\d+|[—–-])\s+(\d+|[—–-])\s+(\d+|[—–-])\s+(\d+|[—–-])\s+"
                      r"(\d+(?:[.,]\d+)?|[—–-])\s*$", re.IGNORECASE)
LEVEL_WORDS = re.compile(r"\s(?:базов\w*\s+высш|специализированн\w*\s+высш|высш\w*\s+образовани|бакалавриат|"
                         r"специалитет|магистратур)", re.IGNORECASE)


def admission_table(pages):
    """Таблица раздела /sveden/ «Информация о результатах приёма» в PDF: код, название, уровень, форма,
    зачислено на федеральный, региональный, местный бюджет и платное, средний балл.
    Два вида строк: всё в одной строке, уровень и форма цифрами (СПбГУ: «01.03.01 Математика 1 1 58 0 0 4 95,16»)
    или строка направления и под ней строки по формам (МФТИ: «Очная 15 0 0 2 289.60»).
    → {"year", "rows": [как sveden.admission_results]} или None, если это не она.
    Год — из заголовка («за 2025 год»); нет — None (тогда год ставит тот, кто загружает)."""
    first = pages[0][1] if pages else ""
    code = DIRECTION.search(first)
    head = first[:code.start()] if code else first
    if not TITLE.search(head) or not re.search(r"средн\w*\s+сумм", head, re.IGNORECASE) \
            or re.search(r"минимальн\w*\s+сумм", head, re.IGNORECASE):
        return None
    title = " ".join(line for line in head.splitlines() if TITLE.search(line) or re.search(r"\bгод", line))
    years = set(YEAR.findall(title))
    year = int(years.pop()) if len(years) == 1 else None
    rows, buffer, block = [], "", None
    for line in "\n".join(t for _, t in pages).splitlines():
        line = line.strip()
        start = re.match(r"^(?:\d{1,3}\s+)?(\d{2}\.\d{2}\.\d{2})\b\s*(.*)$", line)
        if start:
            buffer = f"{start.group(1)} {start.group(2)}".strip()
            block = {"direction": start.group(1), "text": start.group(2)}
        elif block is not None:
            form = FORM_ROW.search(line)
            if form:
                buffer = ""
                block["text"] = f"{block['text']} {line[:form.start()]}".strip()
                values = form.groups()
                if all(not v[0].isdigit() for v in values[1:]):
                    continue  # «-»: по этой форме не учат
                level_text = block["text"].lower()
                if "магистр" in level_text or "аспирант" in level_text:
                    continue
                name = LEVEL_WORDS.split(" " + block["text"], maxsplit=1)[0].strip()
                rows.append(_admission_row(block["direction"], name, "", values[0].lower(), *values[1:]))
                continue
            block["text"] = f"{block['text']} {line}".strip()
            buffer = f"{buffer} {line}" if buffer else ""
        if not buffer:
            continue
        match = ADMISSION_ROW.match(buffer)
        if match:
            buffer, block = "", None
            code, name, level, form, federal, regional, local, paid, avg = match.groups()
            if level in ("1", "2"):
                rows.append(_admission_row(code, name, LEVELS[level], FORMS[form], federal, regional, local, paid, avg))
        elif len(buffer) > 400:  # не строка таблицы
            buffer = ""
    return {"year": year, "rows": rows}


def _admission_row(code, name, level, form, federal, regional, local, paid, avg):
    avg = avg.replace(",", ".") if avg[0].isdigit() else ""
    clean = [v if v[0].isdigit() else "" for v in (federal, regional, local, paid)]
    return {"direction": code, "direction_name": name, "level": level, "form": form,
            "federal": clean[0], "regional": clean[1], "local": clean[2], "paid": clean[3], "avg": avg,
            "avg_budget": avg, "avg_paid": ""}
