"""Перечень направлений, контрольные цифры и вступительные испытания МГУ (cpk.msu.ru/files/2026/kcp_bak.pdf) и
минимальные баллы (cpk.msu.ru/files/2026/minimum.pdf). Без ИИ.

kcp_bak.pdf — большая таблица на всю страницу: слева факультет и код направления (объединённая ячейка), в середине
строка программы с местами, справа — испытания по приоритетам. Построчный текст PDF перемешивает колонки,
поэтому читаем с координатами (pypdf, visitor_text): строка программы начинается словами «Специальность» или
«Направление подготовки» в колонке программ, а её испытания — всё, что стоит в колонке испытаний на её высоте.

    математика (ДВИ, письменно) (1)         → ДВИ — отдельный предмет «dvi» (дополнительное испытание вуза)
    математика (ЕГЭ) (2)                    → предмет ЕГЭ
    физика (ЕГЭ) или биология (ЕГЭ) (4)     → предметы на выбор (одна группа)

minimum.pdf — текст по пунктам: «1.3. Для поступающих на механико-математический факультет … по специальности
«Фундаментальная математика и механика»: математика – 70 баллов; физика – 55 баллов». Где баллов нет («на уровне
минимального количества, установленного Рособрнадзором»), минимум не записывается: числа там нет.

Здесь нет Django и нет сети: на входе байты PDF.
"""
import io
import re

from .exams import SUBJECT
from .nametables import key

PROGRAM_START = re.compile(r"^(?:Специальность|Направление подготовки|Укрупненная группа)\b", re.IGNORECASE)
CODE = re.compile(r"^(\d{2}\.\d{2}\.\d{2})$")
PRIORITY = re.compile(r"\(\s*(\d)\s*\)")
EXAM = re.compile(r"(?:\bили\s+)?([а-яё][а-яё ]*?)\s*\(\s*(ЕГЭ|ДВИ)[^)]*\)", re.IGNORECASE)
QUOTED = re.compile(r"[\"«“]([^\"»”]+)[\"»”]")
PROGRAMS = re.compile(r"(?:образовательн\w*\s+)?(?:программ\w*|профил\w*)\s*[:]?\s*(.*)", re.IGNORECASE)
LEFT, PROGRAM_COLUMN, EXAM_MARGIN = 60, (70, 600), 80  # x колонок на странице 1138 pt


def _items(page):
    found = []

    def visit(text, cm, tm, font_dict, font_size):
        if text.strip():
            found.append((round(tm[5] * cm[3] + cm[5]), round(tm[4] * cm[0] + cm[4]), re.sub(r"\s+", " ", text).strip()))

    page.extract_text(visitor_text=visit)
    return found


def _lines(items):
    """[(y, x, текст)] → строки сверху вниз: [(y, x первого куска, текст)]. Куски одной высоты склеиваются."""
    rows = []
    for y, x, text in sorted(items, key=lambda i: (-i[0], i[1])):
        if rows and abs(rows[-1][0] - y) <= 2:
            rows[-1] = (rows[-1][0], rows[-1][1], rows[-1][2] + " " + text)
        else:
            rows.append((y, x, text))
    return rows


CREATIVE = re.compile(r"ДВИ\s+творческой\s+направленности", re.IGNORECASE)
FORM_NOTE = re.compile(r"\(\s*(?:письменно|устно)[^)]*\)|\(\s*один по выбору поступающего\s*\)|\(\s*по выбору\s*\)",
                       re.IGNORECASE)


def header_y_of(items):
    return next((y for y, _, t in items if t.startswith("Вступительные испытания")), 0)


def _headings(items):
    """Заголовки факультетов в левой колонке → [(y, название)] сверху вниз. Название может занимать две строки."""
    merged = []
    for y, x, text in sorted(items, key=lambda i: -i[0]):
        if merged and merged[-1][2] - y <= 16:
            merged[-1] = (merged[-1][0], merged[-1][1] + " " + text, y)
        else:
            merged.append((y, text, y))
    return [(y, text) for y, text, _ in merged]


def split_blocks(text):
    """Испытания всей страницы → [[(текст, приоритет)]] по одному блоку на программу. Каждое испытание кончается
    номером приоритета в скобках; блок кончается там, где номер перестаёт расти (началась следующая программа).
    Строки колонки лежат на разной высоте относительно строки программы, поэтому по высоте их не делим."""
    text = FORM_NOTE.sub(" ", text)
    blocks, last, previous = [], 0, 0
    for m in PRIORITY.finditer(text):
        number = int(m.group(1))
        if not blocks or number <= previous:
            blocks.append([])
        blocks[-1].append((text[last:m.start()], number))
        previous, last = number, m.end()
    if text[last:].strip():
        blocks.append([(text[last:], 0)])  # хвост без номера — разобрать не сможем, блок пометится ошибкой
    return blocks


def parse_exam_block(block):
    """[(текст, приоритет)] → [(код предмета, группа выбора или None, предмет, "ЕГЭ"|"ДВИ")] по приоритетам, либо None,
    если часть текста не понята: числа приоритетов не подряд, неизвестный предмет, лишние слова.
    Предмет ДВИ записывается как dvi: что именно сдают, видно по предмету ЕГЭ рядом.
    Несколько предметов в одном приоритете — один из них на выбор (одна группа)."""
    subjects, choice = [], 0
    numbers = [n for _, n in block]
    if not numbers or 0 in numbers or numbers != list(range(numbers[0], numbers[0] + len(numbers))):
        return None
    for body, number in block:
        creative = CREATIVE.search(body)
        if creative:
            subjects.append(("dvi", None, "творческое", "ДВИ"))
            body = CREATIVE.sub(" ", body)
        exams = list(EXAM.finditer(body))
        if re.sub(r"[\s,]|\bили\b", "", EXAM.sub(" ", body), flags=re.IGNORECASE):
            return None
        if not exams and not creative:
            return None
        group = None
        if len(exams) > 1:
            choice += 1
            group = choice
        for m in exams:
            name = SUBJECT.fullmatch(m.group(1).strip())
            if name is None:
                return None
            kind = m.group(2).upper()
            subjects.append(("dvi" if kind == "ДВИ" else name.lastgroup, group, name.lastgroup, kind))
    return subjects


def parse_kcp(content):
    """Байты PDF → ({"rows": [...], "problems": [...]}).
    Строка: {"faculty", "text": «Специальность "…" (образовательная программа "…")»,
             "exams": [(код предмета, группа, предмет ДВИ или ЕГЭ, "ЕГЭ"|"ДВИ")]}"""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    rows, problems, carried = [], [], ""  # факультет без заголовка на странице — тот же, что на прошлой
    for number, page in enumerate(reader.pages, start=1):
        items = _items(page)
        header = next((x for _, x, t in items if t.startswith("Вступительные испытания")), None)
        if header is None:
            continue
        exam_x = header - EXAM_MARGIN
        # шапка таблицы кончается строкой «поступающих)**»; ниже — строки программ, ещё ниже — сноски
        table_top = next((y for y, x, t in items if x >= exam_x and t.startswith("поступающих)")), header_y_of(items) - 40)
        exam_items = [i for i in items if i[1] >= exam_x and i[0] < table_top - 3]
        if not exam_items:
            continue
        table_bottom = min(y for y, _, _ in exam_items) - 25  # ниже последней строки испытаний идут сноски
        left = [i for i in items if i[1] < LEFT and table_bottom <= i[0] < table_top]
        headings = _headings([i for i in left if not CODE.match(i[2])])
        starts = [(y, t) for y, x, t in _lines([i for i in items if PROGRAM_COLUMN[0] <= i[1] <= 200
                                                 and table_bottom <= i[0] < table_top])
                  if PROGRAM_START.match(t)]
        # Часть строк программ pypdf отдаёт без координат (0, 0). Такую строку ставим на высоту кода направления
        # в левой колонке, у которого своей строки программы рядом нет — по порядку сверху вниз
        lost = [t for y, x, t in items if y == 0 and x == 0 and PROGRAM_START.match(t)]
        codes = sorted((y for y, x, t in items if x < LEFT and CODE.match(t) and table_bottom <= y < table_top),
                       reverse=True)
        fixed = {}
        for code_y in codes:
            if not lost:
                break
            if not any(code_y - 15 <= y <= code_y + 60 for y, _ in starts):
                starts.append((code_y + 10, lost[0]))
                fixed[code_y + 10] = lost.pop(0)
        starts.sort(key=lambda s: -s[0])
        if not starts or not (headings or carried):
            problems.append(f"страница {number}: не нашёл факультет или строки программ")
            continue
        exam_text = " ".join(t for _, _, t in _lines(exam_items))
        blocks = split_blocks(exam_text)
        if len(blocks) != len(starts):
            problems.append(f"страница {number}: программ {len(starts)}, а наборов испытаний {len(blocks)} — не загружена")
            continue
        for n, (y, _) in enumerate(starts):
            bottom = starts[n + 1][0] + 12 if n + 1 < len(starts) else -1
            text = fixed.get(y) or " ".join(
                t for ly, lx, t in _lines([i for i in items if PROGRAM_COLUMN[0] <= i[1] <= 200])
                if bottom < ly <= y + 12 and not t.startswith("в том числе"))
            exams = parse_exam_block(blocks[n])
            if exams is None:
                problems.append(f"страница {number}: {text[:70]} — испытания не разобраны: {blocks[n]}")
                continue
            above = [t for hy, t in headings if hy >= y - 2]
            if above:
                carried = above[-1]  # ближайший заголовок выше строки
            faculty = carried
            rows.append({"faculty": faculty, "text": text, "exams": exams})
    return {"rows": rows, "problems": problems}


# ---------- minimum.pdf ----------

POINT = re.compile(r"(?m)^\s*(\d+\.\d+)\.\s")
SCORE_AFTER = re.compile(r"([^;:\n]*?)\s*[–—]\s*(\d{2,3})\s+балл", re.IGNORECASE)
SUB_BLOCK = re.compile(r"для поступающих на обучение по([^:]*):", re.IGNORECASE)


def parse_minimum(text):
    """Текст minimum.pdf → [{"head": текст пункта до первого балла, "names": {названия направлений в кавычках},
    "ege": {предмет: балл}, "dvi": балл или None, "blocks": [({названия}, {предмет: балл})]}].
    Пункт «на уровне, установленном Рособрнадзором» баллов не содержит и в результат не попадает."""
    parts = POINT.split(text)
    rules = []
    for number, body in zip(parts[1::2], parts[2::2]):
        if not number.startswith("1.") or not SCORE_AFTER.search(body):
            continue
        body = re.sub(r"\s+", " ", body)
        head = body[:SCORE_AFTER.search(body).end(1)]
        rule = {"head": head, "names": {stem(n) for n in QUOTED.findall(head)}, "ege": {}, "dvi": None, "blocks": []}
        if re.search(r"дополнительн\w*\s+вступительн|творческой\s+направленности", body, re.IGNORECASE):
            rule["dvi"] = int(SCORE_AFTER.search(body).group(2))
        else:
            pieces = SUB_BLOCK.split(body)
            if len(pieces) > 1:  # «для поступающих на обучение по специальности «X»: математика – 70 баллов; …»
                for names, chunk in zip(pieces[1::2], pieces[2::2]):
                    rule["blocks"].append(({stem(n) for n in QUOTED.findall(names)}, _scores(chunk)))
            else:
                rule["ege"] = _scores(body)
        for names, _ in rule["blocks"]:
            rule["names"] |= names
        rules.append(rule)
    return rules


def _scores(text):
    found = {}
    for m in SCORE_AFTER.finditer(text):
        subject = None
        for s in SUBJECT.finditer(m.group(1)):
            subject = s.lastgroup
        if subject:
            found.setdefault(subject, int(m.group(2)))
    return found


def stem(text):
    """Слова обрезаны до 4 букв: «Фундаментальные» и «Фундаментальная», «высшую школу» и «Высшая школа» совпадают."""
    return " ".join(w[:4] for w in key(text).split())


def _has_faculty(head, faculty):
    words = [w[:4] for w in key(faculty).split() if len(w) > 3 and w != "факультет"]
    heads = {w[:4] for w in key(head).split()}
    return bool(words) and all(w in heads for w in words)


def minimum_for(rules, faculty, direction):
    """Минимальные баллы строки перечня: ({предмет: балл}, балл ДВИ или None). Пункт относится к строке, если в нём назван
    её факультет и — когда пункт называет направления — её направление."""
    direction_stem = stem(direction)
    ege, dvi = {}, None
    for rule in rules:
        if not _has_faculty(rule["head"], faculty):
            continue
        if rule["names"] and direction_stem not in rule["names"]:
            continue
        if rule["dvi"] is not None:
            dvi = rule["dvi"]
        ege.update(rule["ege"])
        for names, scores in rule["blocks"]:
            if direction_stem in names:
                ege.update(scores)
    return ege, dvi


def row_names(text):
    """Строка программы → (название направления, [названия программ]): «Специальность "Фундаментальные математика и механика"
    (образовательная программа "Математика") (очная форма…)» → ("Фундаментальные математика и механика", ["Математика"])."""
    quoted = QUOTED.findall(text)
    if not quoted:
        return "", []
    program_part = re.search(r"\((?:образовательн\w*\s+)?(?:программ\w*|профил\w*)[^)]*", text)
    programs = QUOTED.findall(program_part.group(0)) if program_part else []
    return quoted[0].strip(), [p.strip() for p in programs]
