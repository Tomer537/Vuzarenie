"""Сбор фото вузов с Яндекс Карт.

По умолчанию сохраняем только ссылки (картинки грузятся прямо с Яндекса).
download=True: скачать → уменьшить → сохранить в media/ (не зависим от Яндекса).
В обоих режимах каждое фото сразу проверяем: битое сохраняется с is_broken=True,
на сайт не попадает и второй раз не добавляется.

Вызывается из команд fetch_photos и check_photos. Сам разбор страниц Яндекса — в yandex_photos.py.
"""
from io import BytesIO

import requests
from django.core.files.base import ContentFile
from django.db.models import Max
from django.utils import timezone
from PIL import Image, ImageOps, UnidentifiedImageError

from . import yandex_photos as yandex
from .models import UniversityPhoto

MAX_SIDE = 1600   # px: больше плитке не нужно, а файл получается в разы легче
QUALITY = 82      # качество WebP: на глаз как оригинал, весит ~150–300 КБ


def to_webp(data):
    """Байты любой картинки → байты WebP не больше MAX_SIDE. Не картинка или слишком мелкая → None."""
    try:
        image = Image.open(BytesIO(data))
        image = ImageOps.exif_transpose(image)  # фото с телефона бывают «лёжа на боку»
    except (UnidentifiedImageError, OSError):
        return None
    if min(image.size) < yandex.MIN_SIDE:  # логотипы и иконки
        return None
    image = image.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))  # уменьшает с сохранением пропорций, не увеличивает
    out = BytesIO()
    image.save(out, "WEBP", quality=QUALITY)
    return out.getvalue()


def apply_probe(photo, found):
    """Результат yandex.probe_photo → поля фото (без сохранения).

    None — фото битое: адрес и размеры не трогаем, вдруг Яндекс отдаст его позже (check_photos).
    """
    photo.checked_at = timezone.now()
    photo.is_broken = found is None
    if found is not None:
        photo.source_url, photo.width, photo.height = found


def check_photo(photo, session):
    """Перепроверка уже собранного фото (команда check_photos), без сохранения.

    Скачанное (есть файл): файл на месте и читается → не битое, пустые размеры заполняем из файла;
    файла нет → битое. Только ссылка: спрашиваем Яндекс заново (probe_photo), перед запросом пауза.
    Ошибки Яндекса (YandexError, CaptchaError) пробрасываются наверх — их ловит команда.
    """
    if not photo.image:
        yandex.pause()
        apply_probe(photo, yandex.probe_photo(session, photo.source_key))
        return
    photo.checked_at = timezone.now()
    size = None
    if photo.image.storage.exists(photo.image.name):
        with photo.image.open("rb") as file:
            size = yandex.image_size(file.read())
    photo.is_broken = size is None
    if size and not (photo.width and photo.height):
        photo.width, photo.height = size


def collect_for(university, limit, download=False, log=print):
    """Добавляет фото вуза, пока видимых не станет limit. Возвращает (новых рабочих, новых битых).

    Видимые — с галочкой «Показывать» и не битые. Уже добавленные (в том числе скрытые
    и битые) второй раз не добавляются.
    Ошибки Яндекса (YandexError, CaptchaError) пробрасываются наверх — их ловит команда.
    """
    visible = university.photos.filter(is_visible=True, is_broken=False).count()
    if visible >= limit:
        log(f"  уже есть {visible} фото — пропускаю")
        return 0, 0

    session = requests.Session()
    yandex.pause()  # пауза между вузами: перед первым запросом каждого, кто ещё не набрал фото
    keys = yandex.fetch_photo_keys(session, university.yandex_maps_url)
    log(f"  на странице фото: {len(keys)}")

    known = set(university.photos.values_list("source_key", flat=True))
    position = (university.photos.aggregate(m=Max("position"))["m"] or 0) + 1
    new, broken = 0, 0
    for key in keys:
        if visible + new >= limit:
            break
        if key in known:
            continue
        photo = UniversityPhoto(
            university=university, source_key=key, position=position,
            source_url=yandex.photo_url(key, yandex.SIZES[0]),
        )
        yandex.pause()
        if download:
            found = yandex.download_photo(session, key)
            content = to_webp(found[1]) if found else None
            photo.checked_at = timezone.now()
            photo.is_broken = content is None
            if content is not None:
                photo.source_url = found[0]
                photo.width, photo.height = yandex.image_size(content)
                photo.image.save(f"{key.replace('/', '_')}.webp", ContentFile(content), save=False)
        else:
            apply_probe(photo, yandex.probe_photo(session, key))
        photo.save()
        position += 1
        if photo.is_broken:
            broken += 1
        else:
            new += 1
    return new, broken
