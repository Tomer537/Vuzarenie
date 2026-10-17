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
CHOICE = re.compile(r"/|\bили\b|по\s+выбору|на\s+выбор", re.IGNORECASE)
SCORE = re.compile(r"(?<![\d.])(\d{2,3})(?![\d.])")


def parse_cell(text):
    """«Математика – 75; Физика / Информатика – 75; Русский язык – 70» →
    [("math", 75, None), ("physics", 75, 1), ("informatics", 75, 1), ("russian", 70, None)]"""
    result, group = [], 0
    for part in re.split(r"[;\n]|,(?=\s*[А-ЯЁA-Z])", text):
        found = list(dict.fromkeys(m.lastgroup for m in SUBJECT.finditer(part)))
        if not found:
            continue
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
    exam_columns = [i for i, label in enumerate(labels) if EXAM_HEADER.search(label) and i not in subject_columns]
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
            subjects = _unique(parse_cell(rest))
            if len(subjects) >= 2:
                found.append({"direction": match.group(1), "department": "", "subjects": subjects})
    return found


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
