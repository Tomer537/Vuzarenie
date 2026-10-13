"""Сборщик новостей: скачивает источники, разбирает и сохраняет в базу.

Запускается командой python manage.py fetch_news (см. management/commands).
"""
import logging
import time
from urllib.parse import urljoin, urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from django.db import IntegrityError
from django.utils import timezone

from . import parsers
from .models import NewsItem, NewsSource

logger = logging.getLogger(__name__)

# Представляемся честно: админ сайта вуза видит, кто к нему ходит.
# Только латиница: HTTP-заголовки не умеют в кириллицу (будет UnicodeEncodeError).
# TODO: когда будет домен, добавить его сюда (например, +https://vuzorenie.ru/bot)
USER_AGENT = "VuzorenieNewsBot/0.1 (university news for applicants)"
# Для сайтов, которые блокируют незнакомых ботов (включается галочкой у источника)
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.0 Safari/605.1.15"
)
TIMEOUT = 15        # секунд ждём ответа, потом сдаёмся
DELAY = 2           # секунд паузы между запросами к одному сайту
MAX_SIZE = 5_000_000  # больше 5 МБ не качаем: новостной страницы столько не бывает

_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT
# Повторы: сервер может закрыть «старое» соединение, которое session держит открытым
# (RemoteDisconnected). Тогда пробуем ещё раз на новом соединении, с паузой 1 → 2 с.
_retry = Retry(total=2, connect=2, read=2, status=0, backoff_factor=1, allowed_methods=["GET"])
_session.mount("https://", HTTPAdapter(max_retries=_retry))
_session.mount("http://", HTTPAdapter(max_retries=_retry))
_last_hit = {}    # когда последний раз ходили на сайт → для паузы


class FetchError(Exception):
    pass


def fetch(url, as_browser=False, max_size=MAX_SIZE):
    """Скачивает страницу вежливо: пауза между запросами к сайту, таймаут. Возвращает байты.

    robots.txt не проверяем (решение команды 02.10.2026), поэтому особенно важно
    ходить редко: пауза DELAY и запуск fetch_news не чаще раза в несколько часов.
    as_browser=True — подписываемся как Safari.
    max_size — больше скольких байт не качаем (документам вузов можно разрешить больше).
    """
    headers = {"User-Agent": BROWSER_USER_AGENT} if as_browser else {}

    host = urlsplit(url).netloc
    wait = DELAY - (time.monotonic() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    _last_hit[host] = time.monotonic()

    try:
        response = _session.get(url, timeout=TIMEOUT, headers=headers)
        response.raise_for_status()  # 404, 500 и т. п. → исключение
    except (requests.RequestException, ValueError) as e:  # ValueError — например, кривой адрес
        raise FetchError(str(e)) from e
    if len(response.content) > max_size:
        raise FetchError("слишком большой ответ")
    return response.content


def parse_source(source, content):
    """Байты страницы → список новостей (словари) по правилам источника."""
    if source.kind == NewsSource.Kind.RSS:
        return parsers.parse_feed(content, source.url)
    if source.kind == NewsSource.Kind.TILDA:
        return parsers.parse_tilda(content)
    if source.kind == NewsSource.Kind.JSON:
        return parsers.parse_json(
            content, source.link_base or source.url, source.item_selector, source.title_selector,
            source.link_selector, source.date_selector, source.summary_selector,
        )
    if not source.item_selector:
        raise FetchError("для HTML-источника не задан «Блок новости»")
    return parsers.parse_html(
        content, source.url, source.item_selector, source.title_selector,
        source.link_selector, source.date_selector, source.summary_selector,
    )


def collect(source, save=True):
    """Обрабатывает один источник. Возвращает (найдено, новых).

    save=False — «пробный прогон»: ничего не пишем в базу, только смотрим,
    что нашлось (удобно, когда подбираешь селекторы в админке).
    """
    try:
        items = parse_source(source, fetch(source.url, source.as_browser))
    except Exception as e:  # любая ошибка одного сайта не должна ронять весь сбор
        source.last_error = f"{type(e).__name__}: {e}"[:1000]
        source.last_checked_at = timezone.now()
        if save:
            source.save(update_fields=["last_error", "last_checked_at"])
        raise

    created = 0
    if save:
        status = NewsItem.Status.PUBLISHED if source.auto_publish else NewsItem.Status.PENDING
        hashes = [parsers.url_hash(i["url"]) for i in items]
        known = set(NewsItem.objects.filter(url_hash__in=hashes).values_list("url_hash", flat=True))
        for item, h in zip(items, hashes):
            if h in known:
                continue
            known.add(h)  # одна и та же ссылка может встретиться в ленте дважды
            try:
                NewsItem.objects.create(
                    source=source, university_id=source.university_id, url_hash=h,
                    status=status, **item,
                )
                created += 1
            except IntegrityError:
                pass  # параллельный запуск успел сохранить ту же новость
        source.last_error = ""
        source.last_checked_at = timezone.now()
        source.save(update_fields=["last_error", "last_checked_at"])
    return len(items), created


def collect_all(sources=None, log=print):
    """Обходит все включённые источники. Ошибки пишем в лог и идём дальше."""
    sources = sources if sources is not None else NewsSource.objects.filter(is_active=True)
    total_found = total_new = errors = 0
    for source in sources.select_related("university"):
        try:
            found, new = collect(source)
        except Exception as e:
            errors += 1
            logger.warning("Новости: %s — %s", source, e)
            log(f"✗ {source}: {e}")
            continue
        total_found += found
        total_new += new
        log(f"✓ {source}: найдено {found}, новых {new}")
    return total_found, total_new, errors


# ---------- Поиск лент у вузов ----------

# Частые адреса RSS на русских сайтах (Битрикс, WordPress и т. п.)
FEED_GUESSES = ["/rss/", "/rss.xml", "/news/rss/", "/news/rss.xml", "/feed/"]


def discover_feed(website):
    """Пытается найти RSS у сайта. Возвращает адрес ленты или None.

    1) главная страница: ищем <link rel="alternate" type="application/rss+xml">;
    2) иначе пробуем частые адреса из FEED_GUESSES.
    """
    candidates = []
    try:
        candidates += parsers.find_feed_links(fetch(website), website)
    except FetchError:
        pass
    candidates += [urljoin(website, path) for path in FEED_GUESSES]

    for url in dict.fromkeys(candidates):  # без повторов, порядок сохраняется
        try:
            content = fetch(url)
        except FetchError:
            continue
        if parsers.looks_like_feed(content) and parsers.parse_feed(content, url):
            return url
    return None


# ---------- Для страниц сайта ----------

def feed_for_user(user, limit=20):
    """Лента в профиле: опубликованные новости вузов, которые пользователь лайкнул."""
    return (
        NewsItem.objects
        .filter(status=NewsItem.Status.PUBLISHED, university__favorites__user=user)
        .select_related("university")[:limit]
    )


def for_university(university, limit=5):
    """Последние новости одного вуза — например, для вкладки на странице вуза."""
    return university.news.filter(status=NewsItem.Status.PUBLISHED)[:limit]


def latest_mixed(limit=12, per_university=2, pool=80):
    """Свежие новости разных вузов для бегущей ленты на главной: не больше per_university от одного вуза,
    вузы чередуются (сначала самая свежая новость каждого, потом вторая)."""
    items = list(
        NewsItem.objects
        .filter(status=NewsItem.Status.PUBLISHED)
        .select_related("university")[:pool]
    )
    rounds = [[] for _ in range(per_university)]
    seen = {}
    for item in items:  # уже от новых к старым
        n = seen.get(item.university_id, 0)
        if n < per_university:
            rounds[n].append(item)
            seen[item.university_id] = n + 1
    return [item for round_ in rounds for item in round_][:limit]
