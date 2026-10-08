"""Библиотека карты лежит у нас, а не на чужом CDN (см. static/vendor/maplibre-gl/README.md)."""
import re

from django.conf import settings
from django.test import TestCase

from apps.catalog.models import University


class MapLibraryTests(TestCase):
    def setUp(self):
        University.objects.create(
            name="Тестовый университет", slug="tu", city="Москва", map_point="55.702868, 37.530865",
        )

    def test_page_does_not_wait_for_third_party_cdn(self):
        # Раньше стоял <script src="https://unpkg.com/…"> без defer: если CDN недоступен (VPN, сети с фильтрами),
        # страница вуза ждала его таймаута, и все её скрипты оживали через десятки секунд
        html = self.client.get("/university/tu/").content.decode()
        self.assertNotIn("unpkg.com", html)
        scripts = re.findall(r"<script [^>]*src=\"([^\"]+)\"[^>]*>", html)
        external = [src for src in scripts if re.match(r"(https?:)?//", src)]
        self.assertEqual(external, [], "внешние скрипты на странице вуза")
        tag = re.search(r"<script [^>]*maplibre-gl[^>]*>", html).group(0)
        self.assertIn("defer", tag)
        # библиотека идёт раньше нашего uni-map.js: defer-скрипты выполняются по порядку
        self.assertLess(html.index("maplibre-gl.js"), html.index("uni-map.js"))

    def test_vendor_files_exist(self):
        for name in ("maplibre-gl.js", "maplibre-gl.css", "LICENSE.txt"):
            self.assertTrue((settings.BASE_DIR / "static" / "vendor" / "maplibre-gl" / name).is_file(), name)

    def test_vendor_js_has_no_dangling_source_map_reference(self):
        # collectstatic (ManifestStaticFilesStorage) падает на ссылке на отсутствующий .map — образ бы не собрался
        for name in ("maplibre-gl.js", "maplibre-gl.css"):
            text = (settings.BASE_DIR / "static" / "vendor" / "maplibre-gl" / name).read_text(encoding="utf-8")
            self.assertNotIn("sourceMappingURL", text, name)
