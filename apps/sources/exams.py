"""Вступительные испытания (предметы ЕГЭ) из таблиц и документов вуза. Без ИИ: по словам.

Два вида таблиц:
  список в ячейке   колонка «Вступительные испытания»: «Математика – 75; Физика / Информатика – 75; Русский язык – 70»
                    «;» и перенос строки — разные предметы, «/», «или», «по выбору» — один на выбор,
                    число рядом — минимальный балл
  колонка на предмет  шапка «Математика | Физика | Русский язык», в ячейках — минимальные баллы

Читаются только колонки, у которых в шапке «испытани», «предмет», «ЕГЭ», «экзамен» или название
предмета, — иначе «Информатика и вычислительная техника» (название направления) сошла бы за экзамен.
В тексте документа (правила приёма) — строки с кодом направления, из которых убрано название направления.
"""
import re

from .scoretables import DIRECTION, MAX_HEADER_ROWS

SUBJECTS = [  # код как в справочнике Subject → как пишут вузы
    ("russian", r"русск\w*(?:\s+язык\w*)?"),
    ("math", r"математик\w*(?:\s*\(?профильн\w*\)?)?"),
    ("physics", r"физик[аиуе]\b"),
    ("informatics", r"информатик\w*(?:\s+и\s+икт)?|\bикт\b"),
    ("chemistry", r"хими[яиюе]\b"),
    ("biology", r"биологи[яиюе]\b"),
    ("social", r"обществознани\w*"),
    ("history", r"истори[яиюе]\b"),
    ("literature", r"литератур[аыуе]\b"),
    ("geography", r"географи[яиюе]\b"),
    ("foreign", r"иностранн\w*\s+язык\w*|английск\w*\s+язык\w*"),
    ("creative", r"творческ\w*\s+испытани\w*"),
    ("professional", r"профессиональн\w*\s+испытани\w*"),
    ("dvi", r"дополнительн\w*\s+(?:вступительн\w*\s+)?испытани\w*|\bдви\b"),
]
SUBJECT = re.compile("|".join(f"(?P<{code}>{pattern})" for code, pattern in SUBJECTS), re.IGNORECASE)
EXAM_HEADER = re.compile(r"испытани|предмет|\bегэ\b|экзамен", re.IGNORECASE)
# «Учебные предметы, курсы, дисциплины (модули)» в /sveden/ — это учебный план, а не испытания
NOT_EXAM_HEADER = re.compile(r"учебн\w*\s+предмет|дисциплин|модул|практик", re.IGNORECASE)
CHOICE = re.compile(r"/|\bили\b|по\s+выбору|на\s+выбор", re.IGNORECASE)
SCORE = re.compile(r"(?<![\d.])(\d{2,3})(?![\d.])")
FILLER = re.compile(r"\b(?:и|или|по|на|выбору|выбор|поступающ\w*|егэ|балл\w*|мин\w*|профильн\w*|уров\w*|вступительн\w*|"
                    r"испытани\w*|предмет\w*|приоритет\w*)\b|[\d\W_]+", re.IGNORECASE)
FORM_WORD = re.compile(r"\b(?:очная|очно-заочная|заочная)\b", re.IGNORECASE)


def parse_cell(text):
    """«Математика – 75; Физика / Информатика – 75; Русский язык – 70» →
    [("math", 75, None), ("physics", 75, 1), ("informatics", 75, 1), ("russian", 70, None)]"""
    result, group = [], 0
    # «;», перенос строки и запятая вне скобок — разные испытания: «Математика, физика/информатика, русский язык»
    for part in re.split(r"[;\n]|,(?![^()]*\))", text):
        found = list(dict.fromkeys(m.lastgroup for m in SUBJECT.finditer(part)))
        if not found or len(FILLER.sub(" ", SUBJECT.sub(" ", part)).strip()) > 3:
            continue  # «Б.1.12 Математический анализ II» — дисциплина, а не испытание
        scores = [int(s) for s in SCORE.findall(part) if 0 < int(s) <= 100]
        choice = len(found) > 1 and CHOICE.search(part)
        if choice:
            group += 1
        for i, code in enumerate(found):
            # «Физика – 75 / Информатика – 70»: у каждого свой балл; один балл на всех — общий
            score = scores[i] if len(scores) == len(found) else (scores[0] if len(scores) == 1 else None)
            result.append((code, score, group if choice else None))
    return result


def parse_table(rows):
    """Строки таблицы → [{"direction", "department", "subjects": [(код, мин. балл, группа)]}]."""
    from .scoretables import _row_key  # та же логика строк: код направления, кафедра, строки «кафедра …»

    header = []
    for row in rows[:MAX_HEADER_ROWS]:
        if any(DIRECTION.search(cell) for cell in row):
            break
        header.append(row)
    width = max((len(r) for r in rows), default=0)
    labels = [" ".join(h[i] for h in header if i < len(h)) for i in range(width)]
    subject_columns = {i: m.lastgroup for i, label in enumerate(labels)
                       if (m := SUBJECT.fullmatch(label.strip())) or (m := _only_subject(label))}
    exam_columns = [i for i, label in enumerate(labels)
                    if EXAM_HEADER.search(label) and not NOT_EXAM_HEADER.search(label) and i not in subject_columns]
    if len(subject_columns) < 2 and not exam_columns:
        return []

    found, current = [], None
    for row in rows[len(header):]:
        direction, department = _row_key(row, current)
        if direction is None:
            continue
        if department == "":
            current = direction
        subjects = []
        for i in exam_columns:
            if i < len(row):
                subjects += parse_cell(row[i])
        for i, code in subject_columns.items():
            if i < len(row):
                score = SCORE.search(row[i])
                if score or row[i].strip() in ("+", "да", "✓"):
                    subjects.append((code, int(score.group(1)) if score else None, None))
        subjects = _unique(subjects)
        if direction[3:5] not in ("03", "05"):  # ЕГЭ сдают в бакалавриат и специалитет
            continue
        if len(subjects) >= 2:  # меньше двух предметов — скорее всего, не набор испытаний
            found.append({"direction": direction, "department": department, "subjects": subjects})
    return found


def parse_text(pages, direction_names):
    """Текст документа → то же, что parse_table. Название направления из строки убирается,
    чтобы «Прикладная математика и информатика» не стала двумя экзаменами."""
    found = []
    for _, text in pages:
        if not EXAM_HEADER.search(text):
            continue
        for line in text.splitlines():
            match = DIRECTION.search(line)
            if not match or match.group(1)[3:5] not in ("03", "05"):
                continue
            rest = line[match.end():]
            name = direction_names.get(match.group(1), "")
            if name and rest.strip().lower().startswith(name.lower()):
                rest = rest.strip()[len(name):]
            # Строка таблицы баллов («03.03.02 Физика Физика очная 247 250 …») — не перечень испытаний:
            # там предметы — это названия программ
            if FORM_WORD.search(rest) or any(int(n) > 100 for n in re.findall(r"\d+", rest)):
                continue
            # В строке должен быть только список предметов: «… Прикладная математика, программирование» —
            # название программы, а не испытания
            if len(FILLER.sub(" ", SUBJECT.sub(" ", rest)).strip()) > 3:
                continue
            subjects = _unique(parse_cell(rest))
            # На бакалавриат и специалитет испытаний не меньше трёх; два предмета в строке — скорее название
            # («Английский язык и литература»)
            if len(subjects) >= 3:
                found.append({"direction": match.group(1), "department": "", "subjects": subjects})
    return found


# Строка перечня испытаний: «1 Информатика русский 40 100 письменная*» — приоритет, предмет, язык,
# минимальный и максимальный балл. Без номера приоритета — ещё один предмет на выбор в том же приоритете
LIST_LINE = re.compile(r"^\s*(?:(\d)\s+)?(.*?)\s(\d{2,3})\s+100\b")
PRIORITY_ONLY = re.compile(r"^\s*(\d)\s*(?:\(|$)")
LIST_HEADER = re.compile(r"приоритет\w*", re.IGNORECASE)


def parse_list(pages):
    """Перечень вступительных испытаний по программам (СПбГУ: «Перечень программ и вступительные испытания»):
    строка программы (код, направление, программа, форма, план приёма), под ней испытания по приоритетам.
    → [{"direction", "department": "", "text": направление и программа, "form", "subjects"}]
    Несколько предметов с одним приоритетом — один на выбор."""
    from .pdfresults import DIRECTION as CODE, FORM, joined

    text = "\n".join(t for _, t in pages)
    if not LIST_HEADER.search(text) or not EXAM_HEADER.search(text):
        return []
    first_code = CODE.search(text)
    if first_code and re.search(r"филиал", text[:first_code.start()], re.IGNORECASE):
        return []  # приём в филиал (СПбГУ в Ташкенте) — испытания там свои
    found, block = [], None

    def finish():
        if block and block["direction"][3:5] in ("03", "05"):
            groups = {}
            for _, priority in block["subjects"]:
                groups[priority] = groups.get(priority, 0) + 1
            subjects, choice = [], {}
            for (code, score), priority in block["subjects"]:
                group = choice.setdefault(priority, len(choice) + 1) if groups[priority] > 1 else None
                subjects.append((code, score, group))
            subjects = _unique(subjects)
            if len(subjects) >= 2:
                head = joined(block["head"])
                form = re.search(rf"\b({FORM})\b", head, re.IGNORECASE)
                found.append({"direction": block["direction"], "department": "",
                              "text": head[:form.start()].strip() if form else head,
                              "form": form.group(1).lower() if form else "", "subjects": subjects})

    for line in text.splitlines():
        code = CODE.search(line)
        exam = LIST_LINE.match(line)
        if code and not exam:
            finish()
            block = {"direction": code.group(1), "head": [line[code.end():]], "subjects": [], "priority": None,
                     "reading": True}
            continue
        if block is None:
            continue
        subject = SUBJECT.search(exam.group(2)) if exam else None
        if exam and subject:
            block["reading"] = False
            if exam.group(1):
                block["priority"] = exam.group(1)
            block["subjects"].append(((subject.lastgroup, int(exam.group(3))), block["priority"] or "1"))
        elif PRIORITY_ONLY.match(line):
            block["reading"] = False
            block["priority"] = PRIORITY_ONLY.match(line).group(1)
        elif block["reading"]:
            block["head"].append(line)
    finish()
    return found


# Таблица минимальных баллов (Бауманка, приложение 1 к правилам приёма): колонка на предмет, в ячейке
# балл и под ним приоритет — «46 (III)», «-» если предмета нет. Одинаковый приоритет у нескольких
# предметов — один из них на выбор
MATRIX_HEADER = re.compile(r"наименовани\w*\s+направлени", re.IGNORECASE)
MATRIX_CELL = re.compile(r"(\d{2,3})\s*\(\s*(I{1,3}|IV|V)\s*\)|(?<!\S)[-–—](?!\S)")
# Шапка разбита переносами («Мате-\nматика», «Английс\nкий») — ищем предметы в тексте без пробелов
MATRIX_SUBJECTS = [
    ("russian", r"русск"), ("math", r"матема?т"), ("physics", r"физи(?:к|-?ка)"), ("informatics", r"информ"),
    ("social", r"обществ"), ("history", r"истори"), ("foreign", r"английск|иностран"), ("biology", r"биолог"),
    ("chemistry", r"хими"), ("literature", r"литерату?р"), ("creative", r"творческ"), ("geography", r"географ"),
]


def parse_matrix(pages):
    """→ [{"direction", "department": "", "subjects": [(код, мин. балл, группа)]}] — только бакалавриат
    и специалитет. Разделов бывает несколько (филиалы со своими колонками): у направления берётся первый."""
    text = "\n".join(t for _, t in pages)
    if not re.search(r"минимальн\w*", text, re.IGNORECASE) or not MATRIX_CELL.search(text):
        return []
    found, seen = [], set()
    for section in MATRIX_HEADER.split(text)[1:]:
        first = DIRECTION.search(section)
        if not first:
            continue
        head = re.sub(r"[^а-яё]", "", section[:first.start()].lower().replace("-\n", "").replace("ё", "е"))
        positions = []
        for code, pattern in MATRIX_SUBJECTS:
            match = re.search(pattern, head)
            if match:
                positions.append((match.start(), code))
        columns = [code for _, code in sorted(positions)]
        if len(columns) < 4:
            continue
        codes = list(DIRECTION.finditer(section))
        for n, code in enumerate(codes):
            end = codes[n + 1].start() if n + 1 < len(codes) else len(section)
            cells = MATRIX_CELL.findall(section[code.end():end])[:len(columns)]
            direction = code.group(1)
            if len(cells) != len(columns) or direction in seen or direction[3:5] not in ("03", "05"):
                continue
            seen.add(direction)
            taken = [(subject, int(score), priority) for subject, (score, priority) in zip(columns, cells) if score]
            counts = {}
            for _, _, priority in taken:
                counts[priority] = counts.get(priority, 0) + 1
            groups = {}
            subjects = [(subject, score, groups.setdefault(priority, len(groups) + 1) if counts[priority] > 1 else None)
                        for subject, score, priority in taken]
            if len(subjects) >= 2:
                found.append({"direction": direction, "department": "", "subjects": subjects})
    return found


def parse_subject_rows(rows, city=""):
    """Таблица «строка на предмет» (МИФИ): ОСП | Код | Направление | … | Вступительное испытание
    (общеобразовательное) | Минимальный балл (бюджет) | … | Приоритетность.
    «Физика/Информатика» и «75/75» — предметы на выбор со своими минимумами.
    Строки чужих подразделений (филиалы: ОСП без города вуза) пропускаются.
    → [{"direction", "department": "", "subjects"}] или [], если таблица не такая."""
    if not rows:
        return []
    header = [c.strip().lower() for c in rows[0]]

    def column(pattern, exclude=None):
        return next((i for i, c in enumerate(header) if re.search(pattern, c) and not (exclude and re.search(exclude, c))),
                    None)

    exam = column(r"общеобразовательн|^вступительн\w* испытани\w*$")
    score = column(r"минимальн\w* балл", r"платн|профильн|максимальн")
    unit = column(r"^осп$|подразделени|филиал")
    if exam is None or score is None or not any(DIRECTION.search(c) for c in rows[1] if c):
        return []
    by_direction, order = {}, []
    for row in rows[1:]:
        code = next((DIRECTION.search(c).group(1) for c in row if DIRECTION.search(c)), None)
        if code is None or exam >= len(row) or code[3:5] not in ("03", "05"):
            continue
        if unit is not None and city and city.lower() not in row[unit].lower():
            continue
        names = [n.strip() for n in row[exam].split("/") if n.strip()]
        scores = [int(x) for x in re.findall(r"\d{2,3}", row[score])] if score < len(row) else []
        found = [SUBJECT.fullmatch(n.lower()) or SUBJECT.search(n.lower()) for n in names]
        if not names or None in found:
            continue
        if code not in by_direction:
            by_direction[code] = []
            order.append(code)
        group = (max([g for _, _, g in by_direction[code] if g] or [0]) + 1) if len(names) > 1 else None
        for i, m in enumerate(found):
            value = scores[i] if len(scores) == len(names) else (scores[0] if len(scores) == 1 else None)
            by_direction[code].append((m.lastgroup, value, group))
    return [{"direction": code, "department": "", "subjects": _unique(by_direction[code])}
            for code in order if len(by_direction[code]) >= 2]


def _only_subject(label):
    """Шапка колонки — название предмета, может быть с пометкой: «Математика (мин. балл)»."""
    label = re.sub(r"\(.*?\)|мин\w*\.?\s*балл\w*|балл\w*", "", label, flags=re.IGNORECASE).strip(" ,.-–")
    return SUBJECT.fullmatch(label) if label else None


def _unique(subjects):
    seen, result = set(), []
    for code, score, group in subjects:
        if code not in seen:
            seen.add(code)
            result.append((code, score, group))
    return result
