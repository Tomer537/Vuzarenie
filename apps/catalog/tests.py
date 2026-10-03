from io import BytesIO

from django.test import SimpleTestCase
from PIL import Image

from apps.catalog import yandex_photos as yandex
from apps.catalog.photos import to_webp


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
