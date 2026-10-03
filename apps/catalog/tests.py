import tempfile
from io import BytesIO, StringIO
from unittest import mock

from django.core.files.base import ContentFile
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.catalog import photos
from apps.catalog import yandex_photos as yandex
from apps.catalog.models import University, UniversityPhoto
from apps.catalog.photos import to_webp


def make_image(size, fmt="JPEG", orientation=None):
    """Байты картинки нужного размера; orientation — тег EXIF Orientation (6 — «лёжа на боку»)."""
    out = BytesIO()
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    Image.new("RGB", size, "white").save(out, fmt, exif=exif)
    return out.getvalue()


class FakeResponse:
    def __init__(self, status=200, content=b"", content_type="image/webp", url="https://avatars.mds.yandex.net/x"):
        self.status_code = status
        self.content = content
        self.headers = {"Content-Type": content_type}
        self.url = url

    @property
    def text(self):
        return self.content.decode("utf-8", "replace")


class FakeSession:
    """Вместо requests.Session: отвечает заготовленными ответами по очереди и запоминает адреса."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.urls = []

    def get(self, url, **kwargs):
        self.urls.append(url)
        return self.responses.pop(0)


NOT_FOUND = FakeResponse(404, content_type="application/octet-stream")


class YandexPhotosTests(SimpleTestCase):
    """Разбор ссылок и страниц Яндекс Карт — без интернета и базы."""

    def test_org_id_from_links(self):
        self.assertEqual(yandex.org_id("https://yandex.ru/maps/org/mgu/1234567890/"), "1234567890")
        self.assertEqual(yandex.org_id("https://yandex.ru/maps/org/1234567890/gallery/"), "1234567890")
        self.assertEqual(yandex.org_id("https://yandex.ru/maps/213/moscow/?ll=37.5,55.7&oid=1234567890&z=16"),
                         "1234567890")
        self.assertEqual(yandex.org_id(
            "https://yandex.ru/maps/213/moscow/?ll=37.588124%2C55.768558&mode=poi"
            "&poi%5Bpoint%5D=37.588833%2C55.768713&poi%5Buri%5D=ymapsbm1%3A%2F%2Forg%3Foid%3D40014015655"
            "&tab=gallery&z=18.51"
        ), "40014015655")
        self.assertIsNone(yandex.org_id("https://yandex.ru/maps/-/CDabcXYZ"))
        self.assertIsNone(yandex.org_id(""))

    def test_extract_photo_keys_unescapes_and_dedupes(self):
        html = (
            '<img src="https://avatars.mds.yandex.net/get-altay/1234/2a00abc/S">'
            '{"urlTemplate":"https:\\/\\/avatars.mds.yandex.net\\/get-altay\\/1234\\/2a00abc\\/%s"}'
            '{"urlTemplate":"https:\\u002F\\u002Favatars.mds.yandex.net\\u002Fget-altay\\u002F99\\u002Fx-Y_1\\u002F%s"}'
        )
        self.assertEqual(yandex.extract_photo_keys(html), ["1234/2a00abc", "99/x-Y_1"])

    def test_captcha(self):
        self.assertTrue(yandex.is_captcha("https://yandex.ru/showcaptcha?retpath=…", ""))
        self.assertTrue(yandex.is_captcha("https://yandex.ru/maps/", "<div class='SmartCaptcha'>"))
        self.assertFalse(yandex.is_captcha("https://yandex.ru/maps/org/1/gallery/", "<html>ok</html>"))


class ToWebpTests(SimpleTestCase):
    @staticmethod
    def _jpeg(size):
        out = BytesIO()
        Image.new("RGB", size, "white").save(out, "JPEG")
        return out.getvalue()

    def test_big_photo_is_shrunk(self):
        data = to_webp(self._jpeg((3000, 2000)))
        image = Image.open(BytesIO(data))
        self.assertEqual(image.format, "WEBP")
        self.assertEqual(image.size, (1600, 1067))

    def test_small_and_broken_are_skipped(self):
        self.assertIsNone(to_webp(self._jpeg((200, 200))))  # логотип
        self.assertIsNone(to_webp(b"not an image"))


class ProbePhotoTests(SimpleTestCase):
    """probe_photo: какой размер отдался, его ширина и высота — без сети."""

    def test_falls_back_to_next_size(self):
        session = FakeSession(NOT_FOUND, FakeResponse(content=make_image((1024, 768))))
        self.assertEqual(yandex.probe_photo(session, "1/abc"), (yandex.photo_url("1/abc", "XXL"), 1024, 768))
        self.assertEqual(session.urls, [yandex.photo_url("1/abc", "XXXL"), yandex.photo_url("1/abc", "XXL")])

    def test_all_sizes_missing(self):
        session = FakeSession(*[NOT_FOUND] * len(yandex.SIZES))
        self.assertIsNone(yandex.probe_photo(session, "1/abc"))

    def test_not_an_image(self):
        session = FakeSession(*[FakeResponse(content=b"oops", content_type="text/plain")] * len(yandex.SIZES))
        self.assertIsNone(yandex.probe_photo(session, "1/abc"))

    def test_small_image_is_skipped(self):
        session = FakeSession(FakeResponse(content=make_image((300, 200))))
        self.assertIsNone(yandex.probe_photo(session, "1/abc"))  # логотип

    def test_captcha(self):
        captcha = FakeResponse(content=b"<div class='SmartCaptcha'></div>", content_type="text/html; charset=utf-8",
                               url="https://yandex.ru/showcaptcha?retpath=x")
        with self.assertRaises(yandex.CaptchaError):
            yandex.probe_photo(FakeSession(captcha), "1/abc")

    def test_exif_rotation_swaps_sides(self):
        self.assertEqual(yandex.image_size(make_image((600, 400), orientation=6)), (400, 600))
        self.assertEqual(yandex.image_size(make_image((600, 400))), (600, 400))
        self.assertIsNone(yandex.image_size(b"not an image"))


@mock.patch.object(yandex, "pause")  # без двухсекундных пауз
class CollectForTests(TestCase):
    """collect_for: битые фото сохраняются, но в лимит не идут; повторный запуск не дублирует."""

    def setUp(self):
        self.uni = University.objects.create(name="Тестовый университет", slug="tu", city="Москва",
                                             yandex_maps_url="https://yandex.ru/maps/org/tu/1234567890/")

    @staticmethod
    def probe(session, key):
        return None if key.endswith("bad") else (yandex.photo_url(key, "XXL"), 1024, 768)

    def test_links_mode_saves_broken_and_fills_limit(self, _pause):
        keys = ["1/a", "1/bad", "1/b", "1/c"]
        with mock.patch.object(yandex, "fetch_photo_keys", return_value=keys), \
                mock.patch.object(yandex, "probe_photo", side_effect=self.probe):
            self.assertEqual(photos.collect_for(self.uni, 2, log=lambda message: None), (2, 1))
            self.assertEqual(photos.collect_for(self.uni, 3, log=lambda message: None), (1, 0))
            self.assertEqual(photos.collect_for(self.uni, 3, log=lambda message: None), (0, 0))

        rows = list(self.uni.photos.values_list("source_key", "is_broken", "width", "height"))
        self.assertEqual(rows, [("1/a", False, 1024, 768), ("1/bad", True, None, None),
                                ("1/b", False, 1024, 768), ("1/c", False, 1024, 768)])
        good = self.uni.photos.get(source_key="1/a")
        self.assertEqual(good.source_url, yandex.photo_url("1/a", "XXL"))
        self.assertIsNotNone(good.checked_at)
        self.assertFalse(good.image)

    def test_download_mode_saves_size_and_broken(self, _pause):
        def download(session, key):
            return None if key.endswith("bad") else (yandex.photo_url(key, "XXXL"), make_image((1280, 960)))

        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media), \
                mock.patch.object(yandex, "fetch_photo_keys", return_value=["1/bad", "1/a"]), \
                mock.patch.object(yandex, "download_photo", side_effect=download):
            self.assertEqual(photos.collect_for(self.uni, 5, download=True, log=lambda message: None), (1, 1))
            good = self.uni.photos.get(source_key="1/a")
            self.assertTrue(good.image)
            self.assertEqual((good.width, good.height), (1280, 960))
            bad = self.uni.photos.get(source_key="1/bad")
            self.assertTrue(bad.is_broken)
            self.assertFalse(bad.image)


@mock.patch.object(yandex, "pause")
class CheckPhotosTests(TestCase):
    """Команда check_photos: битое ↔ рабочее, размеры для скачанных, остановка на капче."""

    def setUp(self):
        self.uni = University.objects.create(name="Тестовый университет", slug="tu", city="Москва")

    def add(self, key, **fields):
        return UniversityPhoto.objects.create(university=self.uni, source_key=key,
                                              source_url=yandex.photo_url(key), **fields)

    def run_command(self, *args):
        out = StringIO()
        call_command("check_photos", *args, stdout=out)
        return out.getvalue()

    def test_links_broken_and_fixed(self, _pause):
        was_broken = self.add("1/a", is_broken=True)
        was_ok = self.add("1/b", width=1280, height=960)
        hidden = self.add("1/c", is_visible=False)

        def probe(session, key):
            return (yandex.photo_url(key, "XL"), 800, 600) if key == "1/a" else None

        with mock.patch.object(yandex, "probe_photo", side_effect=probe) as probe_photo:
            output = self.run_command()
        self.assertEqual(probe_photo.call_count, 2)  # скрытое не проверяется
        self.assertIn("Проверено: 2, битых: 1, исправлено: 1", output)

        was_broken.refresh_from_db()
        self.assertFalse(was_broken.is_broken)
        self.assertEqual((was_broken.source_url, was_broken.width, was_broken.height),
                         (yandex.photo_url("1/a", "XL"), 800, 600))
        was_ok.refresh_from_db()
        self.assertTrue(was_ok.is_broken)
        self.assertEqual(was_ok.width, 1280)  # битому размеры не стираем
        hidden.refresh_from_db()
        self.assertIsNone(hidden.checked_at)

    def test_downloaded_files(self, _pause):
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            on_disk = self.add("1/a")
            on_disk.image.save("a.webp", ContentFile(to_webp(make_image((900, 1200)))))
            missing = self.add("1/b", image="universities/tu/missing.webp")

            with mock.patch.object(yandex, "probe_photo") as probe_photo:
                output = self.run_command("--university", "tu")
            probe_photo.assert_not_called()  # скачанные проверяются по диску, без Яндекса
            self.assertIn("Проверено: 2, битых: 1, исправлено: 0", output)

            on_disk.refresh_from_db()
            self.assertEqual((on_disk.width, on_disk.height, on_disk.is_broken), (900, 1200, False))
            missing.refresh_from_db()
            self.assertTrue(missing.is_broken)

    def test_only_unchecked_and_captcha_stops(self, _pause):
        self.add("1/a")
        self.add("1/b")
        self.add("1/c")
        with mock.patch.object(yandex, "probe_photo",
                               side_effect=[("https://x/XXXL", 1280, 960), yandex.CaptchaError("капча")]):
            output = self.run_command("--only-unchecked")
        self.assertIn("проверено 1 из 3", output)
        self.assertEqual(UniversityPhoto.objects.filter(checked_at__isnull=True).count(), 2)

        with mock.patch.object(yandex, "probe_photo", return_value=("https://x/XXXL", 1280, 960)) as probe_photo:
            self.run_command("--only-unchecked")
        self.assertEqual(probe_photo.call_count, 2)  # уже проверенное второй раз не трогаем


class UniversityPhotosViewTests(TestCase):
    def test_broken_and_hidden_photos_are_not_shown(self):
        uni = University.objects.create(name="Тестовый университет", slug="tu", city="Москва")
        shown = UniversityPhoto.objects.create(university=uni, source_key="1/a", source_url="https://x/a",
                                               width=1280, height=960)
        UniversityPhoto.objects.create(university=uni, source_key="1/b", source_url="https://x/b", is_broken=True)
        UniversityPhoto.objects.create(university=uni, source_key="1/c", source_url="https://x/c", is_visible=False)

        response = self.client.get(reverse("university_detail", args=[uni.slug]))
        self.assertEqual(list(response.context["photos"]), [shown])
        self.assertContains(response, 'data-photo-count>1<')
        self.assertContains(response, 'width="1280" height="960"', count=2)  # плитка и вкладка
        self.assertNotContains(response, "https://x/b")
