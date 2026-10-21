"""Обход сайта вуза: сам находит страницы про приём, программы, баллы, кафедры и партнёров. Без ИИ.

Как выбирает, куда идти: у каждой ссылки считается «интерес» по словам в адресе и в тексте ссылки
(«проходные баллы», «priem», «кафедра»…). Сначала скачиваются самые интересные. Новости, события,
фото, английская версия и т. п. пропускаются. Поддомены вуза (priem.bmstu.ru) тоже обходятся.
Откуда брать ссылки: главная, /sveden/education/, sitemap.xml, обычные <a> и меню, которое
сайты на Next.js держат в JSON.

Здесь нет Django: функция скачивания передаётся снаружи, поэтому обход проверяется тестами
на выдуманном сайте без интернета.
"""
import heapq
import json
import re
import xml.etree.ElementTree as ET
from urllib.parse import urldefrag, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup

# Слова в адресе или тексте ссылки → насколько интересна страница
GOOD = [
    # Раздел «Сведения об образовательной организации»: ссылка на него по закону есть на главной,
    # а адрес бывает свой (МФТИ — mipt.ru/vikon/sveden/). «Образование» внутри — программы и результаты приёма
    # Только сам раздел: страниц-описаний программ внутри (/sveden/education/programs/…) у МФТИ сотни,
    # с таким весом они съедали весь обход раньше страниц приёмной комиссии
    (r"сведения\s+об\s+образовательной\s+организации|/sveden/?(?:$|\s)|/sveden/education/?(?:$|\s)", 20),
    (r"проходн|previous_points|passing|ball|балл|прошлых\s+лет|priem-old|prev", 10),
    # Предметы ЕГЭ: «Вступительные испытания», «Перечень испытаний» (у Бауманки — /bachelor/examinations)
    (r"вступительн|испытани|examination|exams|\bегэ\b|ege", 8),
    # Статистика приёма: у МФТИ проходные баллы — pk.mipt.ru/bachelor/statistics/
    (r"статистик|statistic|итоги\s+при[её]м|результат\w*\s+при[её]м|rezul\w*_priem", 10),
    (r"при[её]м|priem|priyom|admission|абитуриент|abitur|поступ|postup|pk\.", 8),
    (r"бакалавр|bachelor|bakalavr|специалитет|specialitet|majors|направлени|napravlen", 6),
    (r"программ|program|образовани|education|sveden", 5),
    (r"кафедр|kafedr|department|факультет|faculty|школ|school|институт|institute", 4),
    (r"партн[её]р|partner|базов\w* кафедр|bazov|яндекс|yandex|т-банк|tbank|тинькофф|сбер|sber|ai\s?360|ии\s?360", 6),
    (r"правила|pravila|rules|конкурс|konkurs|квот|kvot|целев|celev", 6),
    (r"военн|voen|military|vuc|вуц", 6),
    (r"двойн\w* диплом|double|dual|международн|international|зарубеж|abroad|мобильност|mobility|сетев\w* программ", 6),
]
# Такие страницы не обходим: их много, а нужного там нет
SKIP = re.compile(
    r"/(news|novosti|events?|sobytiya|media|photo|foto|video|gallery|galereya|person|persons|staff|people|"
    r"sotrudniki|employees|archive|arhiv|library|biblioteka|search|login|auth|cabinet|lk|en|eng|english|"
    r"tag|tags|calendar|afisha|press|smi|blog)(/|$|\?)|\?(page|sort|print)=|/page/\d+|"
    # Списки поданных заявлений, рейтинги и приказы с фамилиями: страниц сотни, баллов конкурса там нет
    r"/(submitted|ratings?|rankings?|orders?|applications(?:_v2)?|konkursnye-spiski|spiski)(/|$)",
    re.IGNORECASE,
)
# Поддомены, где нет приёма на бакалавриат: дополнительное образование для взрослых, библиотека, музей, почта…
SKIP_HOSTS = re.compile(r"^(?:www\.)?(?:do|dpo|dop|cdo|lib|library|museum|mail|webmail|lk|cabinet|portal|sport|shop|store|"
                        r"forum|wiki|git|gitlab|jira|cloud|disk|video|tv|media|press|en|eng)\.", re.IGNORECASE)
# Подписи ссылок, по которым видно, что поддомен — курсы для взрослых, а не приём на бакалавриат.
# У Бауманки в меню: «Дополнительное образование» → БАУМАНТЕХ (ib.bmstu.ru)
SIDE_SITE_TEXT = re.compile(r"дополнительн\w*\s+(?:профессиональн\w*\s+)?образовани|\bДПО\b|повышени\w*\s+квалификаци|"
                            r"переподготовк|курс\w*\s+для\s+(?:взрослых|специалистов)", re.IGNORECASE)
TRACKING = re.compile(r"^(?:utm_\w+|yclid|gclid|fbclid|from|ref)$", re.IGNORECASE)
SKIP_FILES = re.compile(r"\.(jpe?g|png|gif|svg|webp|ico|mp4|mp3|avi|mov|zip|rar|7z|docx?|xlsx?|pptx?|css|js|xml|json)$", re.I)
DOC_WORDS = re.compile(r"правила|pravila|при[её]м|priem|перечень|конкурс|баллы|ball|стоимост|cost", re.IGNORECASE)
# Документы не про бакалавриат и специалитет и служебные — в конец очереди
OTHER_LEVEL_DOC = re.compile(r"магистр|_mag|аспирант|_asp|ординатур|_ord|_spo\b|среднего\s+профессиональн|"
                             r"расписани|raspisanie|инструкци|instrukc|сроки\s+внесени|deadline|ташкент|tashkent", re.I)
EXAM_DOC = re.compile(r"вступительн\w*\s+испытани|_vi_|минимальн\w*\s+(?:количеств\w*\s+)?балл|minimum|"
                      r"контрольн\w*\s+цифр|kcp|exams", re.IGNORECASE)
RESULTS_DOC = re.compile(r"результат\w*\s+при[её]ма", re.IGNORECASE)


def doc_priority(url, text=""):
    """Чем больше, тем раньше скачиваем документ: про приём на бакалавриат, свежий год — первыми.
    У СПбГУ на одной странице по 6 PDF на каждый год с 2017-го: без этого скачались бы старые."""
    haystack = f"{url} {text}"
    years = [int(y) for y in re.findall(r"(?<!\d)(20[1-3]\d)(?!\d)", haystack)]
    score = interest(url, text) + (max(years) - 2010 if years else 10)
    if EXAM_DOC.search(haystack):  # перечень испытаний нужен только свежий, зато обязательно
        score += 25
    elif RESULTS_DOC.search(haystack):  # результаты приёма — за все годы: из них баллы по годам
        score += 10
    if OTHER_LEVEL_DOC.search(haystack):
        score -= 30
    return score


def site_hosts(domain):
    """bmstu.ru → проверка «наш ли это адрес»: сам домен и любые его поддомены."""
    domain = domain.lower().removeprefix("www.")
    return lambda host: (h := host.lower().split(":")[0]) == domain or h.endswith("." + domain)


def interest(url, text=""):
    haystack = f"{url} {text}".lower()
    return sum(weight for pattern, weight in GOOD if re.search(pattern, haystack))


def clean_url(url):
    """Один адрес — одна страница: без #якоря и меток рекламы (utm_*), с «/» у корня сайта."""
    url, _ = urldefrag(url.strip())
    parts = urlsplit(url)
    if parts.query:
        query = "&".join(q for q in parts.query.split("&") if q and not TRACKING.match(q.split("=", 1)[0]))
        url = parts._replace(query=query).geturl()
    return url.rstrip("/") + "/" if urlsplit(url).path in ("", "/") else url


def links(html, base_url):
    """→ [(адрес, текст ссылки)] из <a href> и из JSON страницы (меню Next.js: поля url/href/link)."""
    soup = BeautifulSoup(html, "html.parser")
    found = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href and not href.startswith(("mailto:", "tel:", "javascript:")):
            found.append((urljoin(base_url, href), a.get_text(" ", strip=True)[:200]))
    script = soup.find("script", id="__NEXT_DATA__")
    if script is not None and script.string:
        try:
            _json_links(json.loads(script.string), base_url, found)
        except ValueError:
            pass
    return found


def _json_links(obj, base_url, found, parent=""):
    """Ссылки из JSON. Текст ссылки — её подпись вместе с подписью пункта меню выше:
    «Дополнительное образование → БАУМАНТЕХ» — по ней видно, что это курсы для взрослых."""
    if isinstance(obj, dict):
        title = str(obj.get("title") or obj.get("name") or "")
        url = next((obj[k] for k in ("url", "href", "link", "slug_url") if isinstance(obj.get(k), str)), "")
        if url.startswith(("/", "http")):
            found.append((urljoin(base_url, url), f"{parent} {title}".strip()[:200]))
        for value in obj.values():
            _json_links(value, base_url, found, title or parent)
    elif isinstance(obj, list):
        for value in obj:
            _json_links(value, base_url, found, parent)


def sitemap_urls(content):
    """sitemap.xml или индекс sitemap → (адреса страниц, адреса вложенных sitemap)."""
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return [], []
    pages, nested = [], []
    for loc in root.iter():
        if loc.tag.rsplit("}", 1)[-1] == "loc" and loc.text:
            (nested if root.tag.endswith("sitemapindex") else pages).append(loc.text.strip())
    return pages, nested


def crawl(site, fetch, limit=300, max_docs=20, max_depth=4, respect_robots=True, log=lambda *_: None,
          fetch_doc=None, start=()):
    """Обходит сайт. fetch(url) → байты или исключение; fetch_doc — то же для документов
    (им можно разрешить файлы побольше), по умолчанию fetch.

    → {"pages": [{"url", "depth", "interest", "content"}], "docs": [{"url", "content"}],
       "skipped": число пропущенных адресов, "robots_blocked": [адреса, запрещённые robots.txt],
       "errors": [(url, ошибка)]}
    Скачивается не больше limit страниц и max_docs документов (PDF с правилами приёма и т. п.).
    start — свои адреса, с которых начать (их обходят первыми и идут по ссылкам дальше).
    """
    site = site if "://" in site else f"https://{site}"
    root = clean_url(site)
    ours = site_hosts(urlsplit(root).netloc)
    robots = _robots(root, fetch) if respect_robots else None

    queue, seen, order = [], set(), 0
    root_host, side_hosts = urlsplit(root).netloc, set()
    docs_queue = []

    def push(url, depth, text=""):
        nonlocal order
        url = clean_url(url)
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not ours(parts.netloc) or url in seen:
            return
        if parts.netloc != root_host and SIDE_SITE_TEXT.search(text):
            side_hosts.add(parts.netloc)  # дальше на этот поддомен не ходим
        if SKIP_HOSTS.match(parts.netloc) or parts.netloc in side_hosts:
            seen.add(url)
            result["skipped"] += 1
            return
        seen.add(url)
        if parts.path.lower().endswith(".pdf"):
            if DOC_WORDS.search(f"{url} {text}"):
                docs_queue.append((-doc_priority(url, text), url))
            return
        if SKIP_FILES.search(parts.path) or SKIP.search(url) or depth > max_depth:
            result["skipped"] += 1
            return
        if robots is not None and not robots.can_fetch("*", url):
            result["robots_blocked"].append(url)
            return
        order += 1
        # Меньше — раньше: сначала интересные, при равенстве — ближе к главной, потом по порядку
        heapq.heappush(queue, (-interest(url, text), depth, order, url))

    result = {"pages": [], "docs": [], "skipped": 0, "robots_blocked": [], "errors": []}
    push(root, 0)
    for url in start:  # свои стартовые страницы (pk.mipt.ru/bachelor/) — первыми
        push(url, 0, "проходные баллы вступительные испытания приём")
    push(urljoin(root, "sveden/education/"), 1, "сведения образование")
    for sitemap in [urljoin(root, "sitemap.xml")]:
        for url in _sitemap_pages(sitemap, fetch, ours):
            push(url, 1)

    while queue and len(result["pages"]) < limit:
        score, depth, _, url = heapq.heappop(queue)
        if urlsplit(url).netloc in side_hosts:  # поддомен узнали как ДПО уже после того, как поставили в очередь
            result["skipped"] += 1
            continue
        try:
            content = fetch(url)
        except Exception as e:  # одна битая страница не должна ронять обход
            result["errors"].append((url, str(e)[:200]))
            continue
        if content[:5] == b"%PDF-":
            result["docs"].append({"url": url, "content": content})
            continue
        result["pages"].append({"url": url, "depth": depth, "interest": -score, "content": content})
        log(f"[{len(result['pages'])}/{limit}] {url}")
        for link, text in links(content, url):
            push(link, depth + 1, text)

    for _, url in sorted(docs_queue)[:max_docs]:
        try:
            result["docs"].append({"url": url, "content": (fetch_doc or fetch)(url)})
            log(f"[документ] {url}")
        except Exception as e:
            result["errors"].append((url, str(e)[:200]))
    return result


def _robots(root, fetch):
    parser = RobotFileParser()
    try:
        parser.parse(fetch(urljoin(root, "robots.txt")).decode("utf-8", "replace").splitlines())
    except Exception:
        return None  # robots.txt нет — ограничений нет
    return parser


def _sitemap_pages(url, fetch, ours, depth=0):
    try:
        pages, nested = sitemap_urls(fetch(url))
    except Exception:
        return []
    pages = [p for p in pages if ours(urlsplit(p).netloc)]
    for child in nested[:20] if depth < 2 else []:
        pages += _sitemap_pages(child, fetch, ours, depth + 1)
    return pages
