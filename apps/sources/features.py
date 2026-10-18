"""Поиск особенностей конкурсов в документах вуза (обычно в правилах приёма). Без ИИ: по словам.

Пример: в правилах приёма написано «…при приёме на специальности 10.05.01, 10.05.03 проводится
оформление допуска к сведениям, составляющим государственную тайну». Правило «secrecy»
находит фразу, рядом — коды направлений, и получается кандидат: конкурсы 10.05.01 и 10.05.03,
особенность «Допуск к гостайне», цитата, страница. Подтверждает его человек в админке.

Слова подобраны широко: лучше найти лишнее (человек отклонит), чем пропустить.
Здесь нет Django: на вход текст, на выход кандидаты — легко проверить тестами.
"""
import re

# код особенности (как в Feature.code) → шаблоны. \w* — любое окончание: «тайна», «тайну», «тайны»
RULES = {
    "secrecy": [
        r"государственн\w*\s+тайн",
        r"допуск\w*\s+к\s+сведениям",
        r"ограничени\w*\s+(?:права\s+)?(?:на\s+)?выезд",
    ],
    "military": [
        r"военн\w*[\s-]+учебн\w*\s+центр",  # «военный учебный центр», «военно-учебный центр»
        r"\bВУЦ\b",
        r"военн\w*\s+кафедр",
        r"военн\w*\s+подготовк",
    ],
    "medical": [
        r"медицинск\w*\s+осмотр",
    ],
    "target": [
        r"целев\w*\s+(?:обучени|квот|при[её]м)",
    ],
    "double_degree": [
        r"двойн\w*\s+диплом",
        r"двух\s+диплом",
        r"\b(?:double|dual)\s+degree",
    ],
    # Только явно зарубежное: «сетевая программа» обычно с российским вузом (у Бауманки — с РХТУ)
    "international": [
        r"(?:совместн|сетев)\w*\s+(?:образовательн\w*\s+)?программ\w*\s+с\s+[^.\n]{0,60}(?:зарубежн|иностранн|"
        r"китай|кнр|инди|казахстан|узбекистан|беларус|вьетнам|франц|герман|итал|испан|сербск|турц|иран|египт|бразил)",
        r"международн\w*\s+(?:образовательн\w*\s+)?программ\w*\s+(?:обучени|бакалавриат|специалитет|магистратур|двойн)",
        r"(?:обучени|учёб|учеб|стажировк|семестр)\w*\s+(?:\w+\s+)?за\s+рубеж",
        r"академическ\w*\s+мобильност",
        r"включ[её]нн\w*\s+обучени",
        r"зарубежн\w*\s+(?:университет|вуз|партн)",
        r"иностранн\w*\s+(?:университет|вуз)",
        r"(?:студенческ\w*\s+)?обмен\w*\s+студент|студенческ\w*\s+обмен",
    ],
}

# Партнёры вуза: компании и инициативы, с которыми есть кафедры и программы. Ищутся отдельно
# от особенностей: это не отметка у конкурса, а подсказка, где искать партнёрскую программу
PARTNER_RULES = {
    "базовая кафедра": [r"базов\w*\s+кафедр"],
    "Яндекс": [r"яндекс", r"\byandex\b"],
    "Т-Банк": [r"т-банк", r"тинькофф", r"\bt-bank\b", r"\btinkoff\b"],
    "Сбер": [r"\bсбер", r"\bsber"],
    # Просто «VK» — это иконка соцсети на каждой странице; нужна компания
    "VK": [r"\bVK\s+(?:Group|Tech|Education|Образовани|Технологи)", r"компани\w*\s+VK\b", r"кафедр\w*\s+VK\b"],
    "Ozon": [r"\bozon\b", r"\bозон\b"],
    "Авито": [r"\bавито\b", r"\bavito\b"],
    "МТС": [r"\bМТС\b"],
    "Лаборатория Касперского": [r"касперск"],
    "Росатом": [r"росатом", r"\brosatom\b"],
    "Роскосмос": [r"роскосмос", r"\broscosmos\b"],
    "AI360": [r"\bAI\s?360\b", r"\bИИ\s?360\b"],
}

DIRECTION_CODE = re.compile(r"\b(\d{2}\.0[345]\.\d{2})\b")  # только бакалавриат (03), магистратура (04), специалитет (05)
BEFORE = 400    # сколько символов до найденной фразы берём в цитату
AFTER = 1600    # и после: списки специальностей обычно идут сразу за фразой
QUOTE_LIMIT = 2000


def find(pages, rules=None):
    """pages — [(«стр. 3», текст), …]. → кандидаты:
    [{"feature": "secrecy", "codes": ["10.05.01", …], "quote": …, "location": "стр. 3"}, …]
    Один кандидат на особенность и место в документе; пересекающиеся находки склеиваются.
    rules — другой словарь правил, например PARTNER_RULES."""
    found = []
    for location, text in pages:
        text = re.sub(r"[ \t\xa0]+", " ", text)
        for feature, patterns in (rules or RULES).items():
            spans = sorted(
                (max(m.start() - BEFORE, 0), min(m.end() + AFTER, len(text)))
                for pattern in patterns for m in re.finditer(pattern, text, re.IGNORECASE)
            )
            for start, end in _merge(spans):
                window = text[start:end]
                found.append({
                    "feature": feature,
                    "codes": sorted(set(DIRECTION_CODE.findall(window))),
                    "quote": _quote(window),
                    "location": location,
                })
    return found


PARTNER_NOISE = re.compile(r"олимпиад|турнир|чемпионат|конкурс\w*\s+(?:школьник|проект)", re.IGNORECASE)
PARTNER_BEFORE, PARTNER_AFTER = 150, 350


def find_partners(pages):
    """Упоминания партнёров. → [{"feature": партнёр, "count", "codes", "quote", "location"}] —
    одна строка на партнёра и документ: цитата вокруг первого упоминания, коды — со всех.
    Упоминание рядом со словами «олимпиада», «турнир», «чемпионат» не считаем: это олимпиада
    компании (например, «Росатом»), а не программа с ней."""
    found = {}
    for location, text in pages:
        text = re.sub(r"[ \t\xa0]+", " ", text)
        for partner, patterns in PARTNER_RULES.items():
            for pattern in patterns:
                for m in re.finditer(pattern, text, re.IGNORECASE):
                    if PARTNER_NOISE.search(text[max(m.start() - 120, 0):m.end() + 120]):
                        continue
                    window = text[max(m.start() - PARTNER_BEFORE, 0):m.end() + PARTNER_AFTER]
                    item = found.get(partner)
                    if item is None:
                        found[partner] = {"feature": partner, "count": 1, "codes": set(DIRECTION_CODE.findall(window)),
                                          "quote": _quote(window), "location": location}
                    else:
                        item["count"] += 1
                        item["codes"] |= set(DIRECTION_CODE.findall(window))
    return [{**item, "codes": sorted(item["codes"])} for item in found.values()]


def _merge(spans):
    merged = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def _quote(text):
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    return text if len(text) <= QUOTE_LIMIT else text[:QUOTE_LIMIT].rsplit(" ", 1)[0] + "…"


def document_pages(content, name=""):
    """Байты документа → [(место, текст)]. PDF — по страницам, остальное считаем HTML/текстом.
    Скан без текста (PDF-картинка) → ValueError: такому документу нужен OCR, сами не угадываем."""
    if content[:5] == b"%PDF-" or name.lower().endswith(".pdf"):
        from io import BytesIO

        import logging

        from pypdf import PdfReader
        from pypdf.errors import PyPdfError

        logging.getLogger("pypdf").setLevel(logging.ERROR)  # «Ignoring wrong pointing object» на каждый PDF

        try:
            reader = PdfReader(BytesIO(content))
            pages = [(f"стр. {n}", page.extract_text() or "") for n, page in enumerate(reader.pages, start=1)]
        except (PyPdfError, ValueError, KeyError) as e:
            raise ValueError(f"PDF не открылся ({type(e).__name__}): файл битый или это не PDF")
        if not any(text.strip() for _, text in pages):
            raise ValueError("в PDF нет текста — это скан, нужен OCR")
        return pages

    return [("", page_text(content))]


# Части JSON страницы Next.js, где лежат меню, подвал и переводы интерфейса — одинаковые на всех страницах.
# Их не читаем: иначе «Военный учебный центр» из меню находился бы на каждой странице сайта
JSON_SKIP_KEYS = {"header", "footer", "burger", "menu", "nav", "navigation", "breadcrumbs", "initialI18nStore",
                  "i18n", "submenu", "sidebar", "social", "contacts"}


def page_text(html):
    """Текст страницы: видимый HTML + содержимое из JSON (сайты на Next.js — bmstu.ru — держат текст там)."""
    import json

    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    script = soup.find("script", id="__NEXT_DATA__")
    data = None
    if script is not None and script.string:
        try:
            data = json.loads(script.string)
        except ValueError:
            pass
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
        tag.decompose()
    parts = [soup.get_text("\n")]
    if data is not None:
        for text in _json_texts(data):
            parts.append(BeautifulSoup(text, "html.parser").get_text("\n") if "<" in text else text)
    return "\n".join(parts)


def _json_texts(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key not in JSON_SKIP_KEYS:
                yield from _json_texts(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _json_texts(value)
    elif isinstance(obj, str) and len(obj) > 2 and not obj.startswith(("http", "/")) and not SERVICE_WORD.match(obj):
        yield obj


# Служебные значения в JSON страницы: slug, тип блока, цвет, id — латиница без пробелов («slider», «#ff9200»)
SERVICE_WORD = re.compile(r"^[\w#./:-]+$", re.ASCII)
