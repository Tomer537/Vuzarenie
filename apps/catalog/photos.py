"""Сбор фото вузов с Яндекс Карт.

По умолчанию сохраняем только ссылки (картинки грузятся прямо с Яндекса).
download=True: скачать → уменьшить → сохранить в media/ (не зависим от Яндекса).

Вызывается из команды fetch_photos. Сам разбор страниц Яндекса — в yandex_photos.py.
"""
from io import BytesIO

import requests
from django.core.files.base import ContentFile
from django.db.models import Max
from PIL import Image, ImageOps, UnidentifiedImageError

from . import yandex_photos as yandex
from .models import UniversityPhoto

MAX_SIDE = 1600   # px: больше плитке не нужно, а файл получается в разы легче
MIN_SIDE = 400    # px: картинки меньше — обычно логотипы и иконки, пропускаем
QUALITY = 82      # качество WebP: на глаз как оригинал, весит ~150–300 КБ


def to_webp(data):
    """Байты любой картинки → байты WebP не больше MAX_SIDE. Не картинка или слишком мелкая → None."""
    try:
        image = Image.open(BytesIO(data))
        image = ImageOps.exif_transpose(image)  # фото с телефона бывают «лёжа на боку»
    except (UnidentifiedImageError, OSError):
        return None
    if min(image.size) < MIN_SIDE:
        return None
    image = image.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))  # уменьшает с сохранением пропорций, не увеличивает
    out = BytesIO()
    image.save(out, "WEBP", quality=QUALITY)
    return out.getvalue()


def collect_for(university, limit, download=False, log=print):
    """Добавляет фото вуза, пока видимых не станет limit. Возвращает число новых.

    Уже добавленные (в том числе скрытые галочкой «Показывать») второй раз не добавляются.
    Ошибки Яндекса (YandexError, CaptchaError) пробрасываются наверх — их ловит команда.
    """
    visible = university.photos.filter(is_visible=True).count()
    if visible >= limit:
        log(f"  уже есть {visible} фото — пропускаю")
        return 0

    session = requests.Session()
    keys = yandex.fetch_photo_keys(session, university.yandex_maps_url)
    log(f"  на странице фото: {len(keys)}")

    known = set(university.photos.values_list("source_key", flat=True))
    position = (university.photos.aggregate(m=Max("position"))["m"] or 0) + 1
    new = 0
    for key in keys:
        if visible + new >= limit:
            break
        if key in known:
            continue
        photo = UniversityPhoto(
            university=university, source_key=key, position=position,
            source_url=yandex.photo_url(key, yandex.SIZES[0]),
        )
        if download:
            yandex.pause()
            content = to_webp(yandex.download_photo(session, key) or b"")
            if content is None:
                continue
            photo.image.save(f"{key.replace('/', '_')}.webp", ContentFile(content), save=False)
        photo.save()
        position += 1
        new += 1
    return new
