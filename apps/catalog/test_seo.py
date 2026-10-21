"""Поисковики: robots.txt, sitemap.xml, мета-теги, иконки (apps/catalog/seo.py, templates/base.html)."""
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.catalog.models import University


class RobotsTests(TestCase):
    def test_robots_txt_closes_private_pages_and_points_to_sitemap(self):
        response = self.client.get("/robots.txt")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/plain"))
        text = response.content.decode()
        for path in ("/admin/", "/profile/", "/login/", "/register/", "/test/result/"):
            self.assertIn(f"Disallow: {path}", text)
        self.assertNotIn("Disallow: /\n", text)  # сайт целиком не закрыт
        self.assertIn("Sitemap: http://testserver/sitemap.xml", text)

    def test_head_request_works(self):
        # Проверяющие сервисы и curl -I спрашивают HEAD: 405 им отвечать нельзя
        for path in ("/robots.txt", "/sitemap.xml", "/favicon.ico"):
            response = self.client.head(path)
            if response.streaming:  # /favicon.ico — FileResponse: дочитать, иначе файл остаётся открытым (ResourceWarning)
                b"".join(response.streaming_content)
            self.assertEqual(response.status_code, 200, path)

    def test_sitemap_url_is_https_behind_proxy(self):
        # Caddy передаёт схему заголовком; без этого в карте сайта были бы http-адреса
        response = self.client.get("/robots.txt", headers={"x-forwarded-proto": "https", "host": "testserver"})
        self.assertIn("Sitemap: https://testserver/sitemap.xml", response.content.decode())


class SitemapTests(TestCase):
    def test_lists_public_pages_and_every_university(self):
        University.objects.create(name="Тестовый университет", slug="tu", city="Москва")
        University.objects.create(name="Второй университет", slug="second", city="Казань")
        response = self.client.get("/sitemap.xml")
        self.assertEqual(response.status_code, 200)
        self.assertIn("xml", response["Content-Type"])
        body = response.content.decode()
        for path in ("/", "/guide/", "/feed/", "/podbor/", "/test/", "/university/tu/", "/university/second/"):
            self.assertIn(f"<loc>http://testserver{path}</loc>", body)

    def test_private_pages_are_not_listed(self):
        body = self.client.get("/sitemap.xml").content.decode()
        for path in ("/admin/", "/profile/", "/login/", "/register/"):
            self.assertNotIn(f"http://testserver{path}<", body)


class MetaTagsTests(TestCase):
    def test_public_page_has_canonical_og_icons_and_is_indexable(self):
        html = self.client.get("/feed/?q=abc").content.decode()
        self.assertIn('<link rel="canonical" href="http://testserver/feed/">', html)  # без параметров
        self.assertIn('<meta property="og:title"', html)
        self.assertIn('<meta property="og:image" content="http://testserver/static/img/og-image.png">', html)
        self.assertIn('rel="icon"', html)
        self.assertIn('<meta name="description"', html)
        self.assertNotIn("noindex", html)

    def test_private_pages_are_noindex(self):
        for name in ("login", "register", "password_reset"):
            html = self.client.get(reverse(name)).content.decode()
            self.assertIn('<meta name="robots" content="noindex, nofollow">', html, name)

    def test_university_page_has_own_title_description_and_structured_data(self):
        University.objects.create(
            name="Тестовый университет", short_name="ТУ", slug="tu", city="Москва",
            website="https://tu.example", description="Старейший вуз.",
        )
        html = self.client.get("/university/tu/").content.decode()
        self.assertIn("<title>ТУ: программы и проходные баллы — Вузорение</title>", html)
        self.assertIn("ТУ, Москва: программы, проходные баллы", html)
        self.assertIn("Старейший вуз.", html)
        self.assertIn('<link rel="canonical" href="http://testserver/university/tu/">', html)
        self.assertIn('"@type":"CollegeOrUniversity"', html)
        self.assertIn('"addressLocality":"Москва"', html)

    def test_structured_data_does_not_break_out_of_script(self):
        University.objects.create(name='Вуз </script><b>"', slug="evil", city="Город")
        html = self.client.get("/university/evil/").content.decode()
        ld = html.split('application/ld+json">')[1].split("</script>")[0]
        self.assertNotIn("<b>", ld)

    def test_verification_tags_come_from_settings(self):
        self.assertNotIn("google-site-verification", self.client.get("/").content.decode())
        with override_settings(GOOGLE_SITE_VERIFICATION="g-token", YANDEX_VERIFICATION="y-token"):
            html = self.client.get("/").content.decode()
        self.assertIn('<meta name="google-site-verification" content="g-token">', html)
        self.assertIn('<meta name="yandex-verification" content="y-token">', html)


class IconsTests(TestCase):
    def test_icons_are_served_from_site_root(self):
        for path, content_type in (("/favicon.ico", "image/x-icon"), ("/apple-touch-icon.png", "image/png")):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertEqual(response["Content-Type"], content_type)
            self.assertGreater(len(b"".join(response.streaming_content)), 100)
