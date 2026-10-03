"""Фото организации с Яндекс Карт.

Здесь нет Django: на вход ссылка или HTML страницы, на выход ключи и адреса фото.
Поэтому функции легко проверять на примерах (apps/catalog/tests.py), не запуская сайт.

Как это устроено у Яндекса:
- у организации есть страница с галереей: https://yandex.ru/maps/org/<имя>/<id>/gallery/
- внутри HTML все фото лежат на avatars.mds.yandex.net и выглядят так:
      https://avatars.mds.yandex.net/get-altay/1234567/2a00000180abcdef/XXXL
  «1234567/2a00000180abcdef» — ключ фото (по нему отсекаем повторы),
  последний кусок — размер: S, M, L, XL, XXL, XXXL, orig.

Официального API для фото у Яндекса нет, поэтому разметка может поменяться,
а при частых запросах Яндекс показывает капчу. Парсер это распознаёт и пишет понятную ошибку.
"""
import re
import time
from urllib.parse import parse_qs, unquote, urlsplit

import requests

# Притворяемся обычным браузером: на «python-requests» Яндекс сразу отвечает капчей
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9",
}
TIMEOUT = 20
PAUSE = 2  # секунд между запросами к Яндексу — чтобы реже ловить капчу

# Размеры от большего к меньшему: берём первый, который отдался
SIZES = ("XXXL", "XXL", "XL")

# Ключ фото внутри HTML/JSON. Слэши в JSON бывают экранированы (\/ или /) —
# перед поиском их возвращаем в «/» (см. unescape).
PHOTO_RE = re.compile(r"https?://avatars\.mds\.yandex\.net/get-altay/(\d+/[\w-]+)")
# id организации в ссылке: …/maps/org/mgu/1234567890/… или …?oid=1234567890
ORG_PATH_RE = re.compile(r"/org/(?:[^/]+/)?(\d{5,})")
OID_ANYWHERE_RE = re.compile(r"[?&]oid=(\d{5,})")


class YandexError(Exception):
    """Понятная ошибка для вывода в команде: нет id, Яндекс не ответил."""


class CaptchaError(YandexError):
    """Капча: дальше спрашивать Яндекс бесполезно, команда останавливается."""


def org_id(url):
    """id организации из ссылки Яндекс Карт или None.

    Понимает:
    - https://yandex.ru/maps/org/mgu/1234567890/
    - https://yandex.ru/maps/org/1234567890/gallery/
    - https://yandex.ru/maps/213/moscow/?ll=…&oid=1234567890&z=16
    - https://yandex.ru/maps/213/moscow/?…&poi%5Buri%5D=ymapsbm1%3A%2F%2Forg%3Foid%3D1234567890&tab=gallery
    Короткие ссылки (yandex.ru/maps/-/CDxxxx) сначала нужно открыть — см. resolve_org_id.
    """
    if not url:
        return None
    parts = urlsplit(url.strip())
    m = ORG_PATH_RE.search(parts.path)
    if m:
        return m.group(1)
    oid = parse_qs(parts.query).get("oid")
    if oid and oid[0].isdigit():
        return oid[0]
    # Ссылка из карточки на карте: oid спрятан внутри poi[uri]=ymapsbm1://org?oid=40014015655
    m = OID_ANYWHERE_RE.search(unquote(unquote(url)))
    return m.group(1) if m else None


def gallery_url(oid):
    return f"https://yandex.ru/maps/org/{oid}/gallery/"


def unescape(html):
    """В JSON внутри страницы слэши записаны как \\/ или \\u002F — делаем обычными."""
    return html.replace("\\u002F", "/").replace("\\u002f", "/").replace("\\/", "/")


def is_captcha(url, html):
    """Яндекс решил, что мы робот: перекинул на showcaptcha или показал SmartCaptcha."""
    return "showcaptcha" in url or "smartcaptcha" in html.lower() or "checkcaptcha" in html


def extract_photo_keys(html):
    """Ключи фото по порядку на странице, без повторов (одно фото встречается в HTML много раз)."""
    keys = []
    seen = set()
    for key in PHOTO_RE.findall(unescape(html)):
        if key not in seen:
            seen.add(key)
            keys.append(key)
    return keys


def photo_url(key, size="XXXL"):
    return f"https://avatars.mds.yandex.net/get-altay/{key}/{size}"


# ---------- Запросы к Яндексу ----------

def _get(session, url, **kwargs):
    try:
        response = session.get(url, headers=HEADERS, timeout=TIMEOUT, **kwargs)
    except requests.RequestException as error:
        raise YandexError(f"Яндекс не ответил: {error}") from error
    return response


def resolve_org_id(session, url):
    """id организации; короткую ссылку yandex.ru/maps/-/… сначала открываем и смотрим, куда она ведёт."""
    oid = org_id(url)
    if oid:
        return oid
    response = _get(session, url, allow_redirects=True)
    oid = org_id(response.url)
    if not oid:
        raise YandexError(
            "в ссылке нет id организации. Нужна ссылка вида https://yandex.ru/maps/org/<имя>/<цифры>/"
        )
    return oid


def fetch_photo_keys(session, url):
    """Открывает галерею организации и возвращает ключи всех фото, что есть в HTML."""
    oid = resolve_org_id(session, url)
    response = _get(session, gallery_url(oid))
    if is_captcha(response.url, response.text):
        raise CaptchaError("Яндекс показал капчу. Подожди 10–30 минут или запусти с другого интернета")
    if response.status_code != 200:
        raise YandexError(f"галерея ответила кодом {response.status_code}")
    return extract_photo_keys(response.text)


def download_photo(session, key):
    """Байты картинки самого большого доступного размера или None."""
    for size in SIZES:
        response = _get(session, photo_url(key, size))
        content_type = response.headers.get("Content-Type", "")
        if response.status_code == 200 and content_type.startswith("image/"):
            return response.content
    return None


def pause():
    time.sleep(PAUSE)
