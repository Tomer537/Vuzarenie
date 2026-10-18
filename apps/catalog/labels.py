"""Подписи для фраз на страницах (docs/redesign-v5/PROMPT.md, раздел 8): всё в одном месте, без запросов к базе.

TYPE_PHRASES — короткие фразы типов интересов для «Вам интересно …» (результат теста, гайд).
AREA_DATIVE  — области в дательном падеже для фразы подбора «Программы по медицине и психологии».
AREA_SHORT   — короткие имена областей для строки программы («Биология» вместо «Биология и экология»).
CITY_IN      — города из базы в предложном падеже: «в Москве». Нового города нет в словаре — «в городе Сочи».
glue_initials — неразрывные пробелы в «им. Н. Э. Баумана», чтобы инициалы не отрывались от фамилии.
"""
import re


TYPE_PHRASES = {
    "realistic": "делать руками и видеть результат",
    "investigative": "разбираться, как всё устроено",
    "artistic": "придумывать и создавать своё",
    "social": "помогать людям",
    "enterprising": "убеждать и вести за собой",
    "conventional": "наводить порядок в делах и цифрах",
}


AREA_DATIVE = {
    "it": "программированию", "math": "математике", "physics": "физике", "chemistry": "химии",
    "biology": "биологии", "medicine": "медицине", "engineering": "машиностроению", "architecture": "архитектуре",
    "economics": "экономике", "management": "менеджменту", "law": "праву", "media": "журналистике",
    "philology": "филологии", "history": "истории", "psychology": "психологии", "design": "дизайну",
}

AREA_SHORT = {
    "it": "Программирование", "math": "Математика", "physics": "Физика", "chemistry": "Химия",
    "biology": "Биология", "medicine": "Медицина", "engineering": "Машиностроение", "architecture": "Архитектура",
    "economics": "Экономика", "management": "Менеджмент", "law": "Юриспруденция", "media": "Журналистика",
    "philology": "Филология", "history": "История", "psychology": "Психология", "design": "Дизайн",
}

CITY_IN = {
    "Владивосток": "Владивостоке", "Долгопрудный": "Долгопрудном", "Екатеринбург": "Екатеринбурге",
    "Казань": "Казани", "Красноярск": "Красноярске", "Москва": "Москве", "Нижний Новгород": "Нижнем Новгороде",
    "Новосибирск": "Новосибирске", "Ростов-на-Дону": "Ростове-на-Дону", "Самара": "Самаре",
    "Санкт-Петербург": "Санкт-Петербурге", "Томск": "Томске",
}

AREAS_LISTED = 2  # словами — одна или две области: «по истории и дизайну»; от трёх — числом, «по 3 областям»


def _areas_count(n):
    """«3 областям», «21 области» — дательный падеж после «по»."""
    return f"{n} {'области' if n % 10 == 1 and n % 100 != 11 else 'областям'}"


def areas_dative(codes, total=None):
    """Кнопка фразы подбора «Программы по [ … ]»: одна или две области словами через «и», больше — «5 областям».
    Ни одной или все (total — сколько областей вообще можно выбрать) — «всем областям»: это один и тот же фильтр.
    codes — в порядке, в котором их показывать."""
    if not codes or (total and len(codes) >= total):
        return "всем областям"
    if len(codes) > AREAS_LISTED:
        return _areas_count(len(codes))
    return join_ru([AREA_DATIVE.get(code, code) for code in codes])


def sentence_longest(area_codes, cities):
    """Самые длинные варианты слов-кнопок фразы подбора — по ним sentence.js заранее резервирует высоту фразы,
    чтобы смена областей, города или суммы не сдвигала страницу: {"areas": […], "city": […], "sum": […]}.

    area_codes — все области, которые можно выбрать; cities — города из списка. В каждом списке несколько
    кандидатов: какой из них займёт больше строк, решает замер в браузере (ширина букв разная)."""
    names = sorted((AREA_DATIVE.get(code, code) for code in area_codes), key=len, reverse=True)
    areas = ["всем областям"]
    if len(names) > AREAS_LISTED:
        areas.append(_areas_count(len(names)))
    if names:
        areas.append(join_ru(names[:AREAS_LISTED]))
    places = sorted({city_in(c) for c in cities if c}, key=len, reverse=True)[:2]
    return {"areas": areas, "city": [city_in("")] + places, "sum": ["введите баллы", "300"]}


def city_in(city):
    """Кнопка фразы «в [ … ]»: «Москве», нет формы — «городе Сочи», город не выбран — «любом городе»."""
    if not city:
        return "любом городе"
    return CITY_IN.get(city, f"городе {city}")


def area_short(code, name=""):
    """Короткое имя области для строки программы; кода нет в словаре — полное имя."""
    return AREA_SHORT.get(code, name)


def join_ru(parts):
    """«а», «а и б», «а, б и в» — перечисление через запятую и «и» перед последним.

    Если в части перед «и» есть придаточное («разбираться, как всё устроено»), оно закрывается запятой:
    «разбираться, как всё устроено, и помогать людям» (как в эталоне, screens/3-rezultat-*)."""
    parts = [p for p in parts if p]
    if len(parts) <= 1:
        return "".join(parts)
    before = parts[-2]
    return ", ".join(parts[:-1]) + (", и " if "," in before else " и ") + parts[-1]


# ---------- Фраза под названием вуза (PROMPT 6.7): «40 программ. Две из них в ваших областях, …» ----------

NUM_WORDS = ["", "одна", "две", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять", "десять"]
NUM_WORDS_DATIVE = ["", "одной", "двум", "трём", "четырём", "пяти", "шести", "семи", "восьми", "девяти", "десяти"]


def number_word(n, dative=False):
    """Число до десяти словами в женском роде («две», «по двум»), больше — цифрами."""
    words = NUM_WORDS_DATIVE if dative else NUM_WORDS
    return words[n] if 0 < n < len(words) else str(n)


def _programs_word(n):
    """«программа», «программы», «программ» — без импорта podbor (labels импортирует quiz, quiz — podbor)."""
    if n % 10 == 1 and n % 100 != 11:
        return "программа"
    return "программы" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "программ"


def _cap(text):
    return text[:1].upper() + text[1:]


def uni_summary(total, mine, enough, has_areas, has_exams):
    """Крупный абзац под названием вуза: {"lead": начало чернилами, "rest": серое продолжение,
    "ask_exams": дописать «Введите баллы, чтобы увидеть шансы.» ссылкой на баллы}.

    total — программ в вузе, mine — из них в областях человека, enough — из mine надёжно или реально.
    Нет областей — только «40 программ.»; нет баллов — вместо шансов просьба ввести баллы."""
    if not total:
        return {"lead": "Программ пока нет.", "rest": "", "ask_exams": False}
    lead = f"{_cap(number_word(total))} {_programs_word(total)}."
    if not has_areas:
        return {"lead": lead, "rest": "", "ask_exams": False}
    if not mine:
        return {"lead": lead, "rest": "В ваших областях нет ни одной.", "ask_exams": False}

    if mine == total:
        where = "Она в вашей области" if total == 1 else "Обе в ваших областях" if total == 2 else "Все в ваших областях"
    elif mine == 1:
        where = "Одна из них в вашей области"
    else:
        where = f"{_cap(number_word(mine))} из них в ваших областях"
    if not has_exams:
        return {"lead": lead, "rest": f"{where}.", "ask_exams": True}

    if not enough:
        chances = "по ней пока не хватает баллов" if mine == 1 else "по ним пока не хватает баллов"
    else:
        if mine == 1:
            whom = "по ней"
        elif enough == mine:
            whom = "по обеим" if mine == 2 else "по всем"
        else:
            whom = f"по {number_word(enough, dative=True)} из них"
        chances = f"{whom} ваших баллов хватает"
    return {"lead": lead, "rest": f"{where}, {chances}.", "ask_exams": False}


# ---------- Имена вузов: инициалы не отрываются («МГТУ им. Н. Э. Баумана», «имени М. В. Ломоносова») ----------

NBSP = "\u00a0"
_AFTER_NAMED = re.compile(r"\b(им\.|имени)\s+", re.IGNORECASE)
_INITIAL = re.compile(r"\b([А-ЯЁA-Z]\.)\s+(?=[А-ЯЁA-Z])")


def glue_initials(text):
    """Неразрывный пробел после «им.» / «имени» и после каждого инициала перед следующим словом с большой буквы:
    «им. Н. Э. Баумана» переносится только целиком. Остальные пробелы не трогаем."""
    if not text:
        return text
    return _INITIAL.sub(r"\1" + NBSP, _AFTER_NAMED.sub(r"\1" + NBSP, text))
