"""Разбор новостей из RSS/Atom и HTML-страниц.

Здесь нет Django: на вход текст страницы, на выход список словарей
{"title", "url", "published_at", "summary"}. Поэтому функции легко
проверять на примерах, не запуская сайт и базу.
"""
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bs4 import BeautifulSoup

SUMMARY_LENGTH = 300  # сколько символов анонса храним
# Если сайт пишет время без пояса («2026-10-02T20:13:16», «02.10.2026»),
# считаем его московским: почти все вузы в базе пишут время по Москве
DEFAULT_TZ = ZoneInfo("Europe/Moscow")

MONTHS = {  # «2 октября 2026» → месяц 10
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4, "мая": 5, "май": 5, "июн": 6,
    "июл": 7, "август": 8, "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12,
}


# ---------- Общие помощники ----------

def clean_text(html_or_text, limit=None):
    """Убирает HTML-теги и лишние пробелы, при необходимости обрезает по слову."""
    if not html_or_text:
        return ""
    text = BeautifulSoup(html_or_text, "html.parser").get_text(" ")
    text = text.replace("\xad", "")  # мягкие переносы &shy; (msu.ru ставит их в каждое слово)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([.,!?;:»)])", r"\1", text)  # «абитуриентов !» → «абитуриентов!»
    if limit and len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + "…"
    return text


def normalize_url(url):
    """Одна новость — один адрес: убираем #якорь и метки utm_*, чтобы не было дублей."""
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith("utm_")]
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, urlencode(query), ""))


def url_hash(url):
    """Короткий «отпечаток» адреса. По нему база отсекает новости, которые уже есть."""
    return hashlib.sha256(normalize_url(url).encode()).hexdigest()


def parse_date(value):
    """Понимает самые частые форматы дат на сайтах вузов. Не понял — вернёт None.

    - RSS:        «Thu, 02 Oct 2026 10:00:00 +0300»
    - ISO / Atom: «2026-10-02T10:00:00+03:00», «2026-10-02»
    - по-русски:  «02.10.2026», «2 октября 2026», «2 октября 2026, 14:30»
    """
    if not value:
        return None
    value = value.strip()

    try:  # формат RSS
        return _aware(parsedate_to_datetime(value))
    except (TypeError, ValueError, IndexError):
        pass

    try:  # ISO; «Z» в конце = UTC (старые версии Python его не понимают)
        return _aware(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        pass

    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", value)
    if m:
        day, month, year = map(int, m.groups())
        return _safe_date(year, month, day, value)

    # «02.10» без года (msu.ru)
    m = re.search(r"\b(\d{1,2})\.(\d{1,2})\b", value)
    if m:
        day, month = map(int, m.groups())
        return _guess_year(month, day, value)

    # «2 октября 2026» или без года: «30 сентября»
    m = re.search(r"(\d{1,2})\s+([а-яё]+)(?:\s+(\d{4}))?", value.lower())
    if m:
        day, word = int(m.group(1)), m.group(2)
        month = _month(word)
        if month:
            if m.group(3):
                return _safe_date(int(m.group(3)), month, day, value)
            return _guess_year(month, day, value)
    return None


def _guess_year(month, day, text):
    """Года нет — значит, этот год. Но если дата получилась в будущем
    (в январе видим «30 декабря»), то это прошлый год."""
    now = datetime.now(timezone.utc)
    date = _safe_date(now.year, month, day, text)
    if date and date > now + timedelta(days=1):
        date = _safe_date(now.year - 1, month, day, text)
    return date


def _month(word):
    for stem, month in sorted(MONTHS.items(), key=lambda x: -len(x[0])):
        if word.startswith(stem):
            return month
    # Сокращения: «окт», «сент», «дек.» — слово из 3+ букв, с которого начинается основа
    word = word.rstrip(".")
    if len(word) >= 3:
        for stem, month in MONTHS.items():
            if stem.startswith(word):
                return month
    return None


def _safe_date(year, month, day, text):
    m = re.search(r"(\d{1,2}):(\d{2})", text)  # время, если оно есть рядом с датой
    hour, minute = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    try:
        return datetime(year, month, day, hour, minute, tzinfo=DEFAULT_TZ)
    except ValueError:
        return None


def _aware(dt):
    """Django с USE_TZ=True хочет даты с часовым поясом; если пояса нет — московское время."""
    return dt if dt.tzinfo else dt.replace(tzinfo=DEFAULT_TZ)


def _item(title, url, published_at=None, summary=""):
    return {
        "title": clean_text(title, 500),
        "url": normalize_url(url),
        "published_at": published_at,
        "summary": clean_text(summary, SUMMARY_LENGTH),
    }


# ---------- RSS и Atom ----------

def _local(tag):
    """'{http://www.w3.org/2005/Atom}entry' → 'entry': отбрасываем пространство имён."""
    return tag.rsplit("}", 1)[-1]


def _child(elem, *names):
    for child in elem:
        if _local(child.tag) in names:
            return child
    return None


def _child_text(elem, *names):
    child = _child(elem, *names)
    return (child.text or "").strip() if child is not None else ""


def parse_feed(content, base_url=""):
    """Разбирает RSS 2.0 и Atom. content — байты или строка ответа сервера."""
    root = ET.fromstring(content)  # битый XML → ET.ParseError, его ловит вызывающий код
    items = []
    for elem in root.iter():
        name = _local(elem.tag)
        if name == "item":  # RSS
            url = _child_text(elem, "link") or _child_text(elem, "guid")
            title = _child_text(elem, "title")
            date = _child_text(elem, "pubDate", "date")
            summary = _child_text(elem, "description", "encoded")
        elif name == "entry":  # Atom: ссылка лежит в атрибуте href
            link = next(
                (c for c in elem if _local(c.tag) == "link" and c.get("rel", "alternate") == "alternate"),
                _child(elem, "link"),
            )
            url = link.get("href", "") if link is not None else ""
            title = _child_text(elem, "title")
            date = _child_text(elem, "published", "updated")
            summary = _child_text(elem, "summary", "content")
        else:
            continue
        if title and url:
            items.append(_item(title, urljoin(base_url, url), parse_date(date), summary))
    return items


def looks_like_feed(content):
    """Это RSS/Atom? Нужно при поиске лент: сервер может отдать HTML вместо XML."""
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return False
    return _local(root.tag) in ("rss", "feed", "RDF")


# ---------- Tilda «Потоки» (Feeds) ----------

def parse_tilda(content):
    """Разбирает ответ API Tilda Feeds: feeds.tildaapi.com/api/getfeed/?feeduid=…

    Сайты на Tilda подгружают новости скриптом уже после загрузки страницы,
    поэтому в HTML их нет. Зато скрипт берёт их из этого адреса в виде JSON:
    {"feedtz": "Europe/Moscow", "posts": [{"title", "url", "date": "2026-09-29 09:00", "descr"}, …]}
    """
    data = json.loads(content)
    # Даты в ленте записаны по времени вуза без пояса: пояс указан один раз в feedtz
    try:
        tz = ZoneInfo(data.get("feedtz") or "Europe/Moscow")
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo("Europe/Moscow")

    items = []
    for post in data.get("posts", []):
        # directlink — если новость в Tilda просто ведёт на другой сайт
        url = post.get("directlink") or post.get("url")
        title = post.get("title")
        if not (url and title):
            continue
        date = None
        if post.get("date"):
            try:
                date = datetime.fromisoformat(post["date"]).replace(tzinfo=tz)
            except ValueError:
                date = parse_date(post["date"])
        items.append(_item(title, url, date, post.get("descr", "")))
    return items


# ---------- Любое JSON API ----------

def _get(obj, path):
    """Достаёт значение по пути с точками: _get(post, "data.title"). Нет пути — None."""
    for key in path.split(".") if path else []:
        if isinstance(obj, dict):
            obj = obj.get(key)
        elif isinstance(obj, list) and key.isdigit() and int(key) < len(obj):
            obj = obj[int(key)]
        else:
            return None
    return obj


def _json_date(value):
    """Дата в JSON бывает строкой, числом (секунды с 1970 года) или словарём."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        if value > 1e11:  # миллисекунды, как в JavaScript
            value /= 1000
        return datetime.fromtimestamp(value, tz=timezone.utc)
    if isinstance(value, dict):
        # {"day": "2", "month": "октября", "year": "2026"} → «2 октября 2026»
        value = " ".join(str(value[k]) for k in ("day", "month", "year") if k in value) or " ".join(map(str, value.values()))
    return parse_date(str(value))


def parse_json(content, base_url, items_path="", title_key="title", link_key="url",
               date_key="date", summary_key=""):
    """Разбирает JSON API сайта вуза. Какие поля где лежат, задаётся в источнике.

    Пример (bmstu.ru): {"items": [{"title": …, "page_url": "/news/…",
    "published_at": {"day": "2", "month": "октября", "year": "2026"}, "preview_text": …}]}
    → items_path="items", link_key="page_url", date_key="published_at", summary_key="preview_text".
    items_path пустой — значит, весь ответ уже список новостей.
    """
    data = json.loads(content)
    posts = _get(data, items_path) if items_path else data
    if not isinstance(posts, list):
        raise ValueError(f"по пути «{items_path or '(весь ответ)'}» не список новостей")

    items = []
    for post in posts:
        title = _get(post, title_key or "title")
        url = _get(post, link_key or "url")
        if not (isinstance(title, str) and isinstance(url, str) and title and url):
            continue
        date = _json_date(_get(post, date_key)) if date_key else None
        summary = _get(post, summary_key) if summary_key else ""
        items.append(_item(title, urljoin(base_url, url), date, summary if isinstance(summary, str) else ""))
    return items


# ---------- HTML-страница раздела «Новости» ----------

def parse_html(content, base_url, item_selector, title_selector="", link_selector="",
               date_selector="", summary_selector=""):
    """Разбирает список новостей по CSS-селекторам.

    item_selector — блок одной новости, например «.news-list .news-item».
    Остальные селекторы ищутся ВНУТРИ этого блока; пустые — берётся разумное
    значение по умолчанию: ссылка — сам блок, если он <a>, иначе первая <a> в блоке;
    заголовок — атрибут title у ссылки или её текст.
    """
    soup = BeautifulSoup(content, "html.parser")
    items = []
    for block in soup.select(item_selector):
        if not link_selector and block.name == "a" and block.get("href"):
            link = block  # весь блок — это и есть ссылка (mirea.ru, mai.ru: <a class="card…" href=…>)
        else:
            link = block.select_one(link_selector or "a[href]")
        if link is None or not link.get("href"):
            continue
        if title_selector:
            title_el = block.select_one(title_selector)
            title = title_el.get_text(" ") if title_el else ""
        else:
            # У ссылки часто есть title="…" с полным заголовком: на странице его
            # могут обрезать «…», а в атрибуте он целиком. Нет атрибута — текст ссылки.
            title = link.get("title") or link.get_text(" ")

        date = None
        if date_selector:
            # Селектор может указывать на сам блок новости (mirea.ru: дата — текст внутри <a class="item">)
            date_el = block.select_one(date_selector) or (block if block.css.match(date_selector) else None)
        else:
            date_el = block.find("time")
        if date_el is not None:
            # у <time datetime="2026-10-02"> точная дата лежит в атрибуте
            date = parse_date(date_el.get("datetime") or date_el.get_text(" "))

        summary_el = block.select_one(summary_selector) if summary_selector else None
        summary = summary_el.get_text(" ") if summary_el else ""

        if title.strip():
            items.append(_item(title, urljoin(base_url, link["href"]), date, summary))
    return items


def find_feed_links(content, base_url):
    """Ищет на странице ссылки на ленты: <link rel="alternate" type="application/rss+xml">."""
    soup = BeautifulSoup(content, "html.parser")
    links = []
    for tag in soup.find_all("link", href=True):
        rel = " ".join(tag.get("rel") or []).lower()
        kind = (tag.get("type") or "").lower()
        if "alternate" in rel and ("rss" in kind or "atom" in kind):
            links.append(urljoin(base_url, tag["href"]))
    return links
