"""TODO: удалить вместе с templates/includes/_diag.html после проверки шапки в Safari."""
from django.urls import reverse

from .test_pages import PagesTestCase


class DiagTests(PagesTestCase):
    """TODO: удалить вместе с templates/includes/_diag.html после проверки шапки в Safari."""

    def test_diag_only_in_debug(self):
        from django.test import override_settings
        with override_settings(DEBUG=True):
            html = self.client.get(reverse("feed")).content.decode()
        self.assertIn("css/diag.css", html)
        self.assertIn("data-diag", html)  # inline-скрипт ставит html[data-diag] из ?diag=…
        with override_settings(DEBUG=False):
            html = self.client.get(reverse("feed")).content.decode()
        self.assertNotIn("diag.css", html)
        self.assertNotIn("data-diag", html)

    def test_header_markup_unchanged_by_diag(self):
        from django.test import override_settings
        with override_settings(DEBUG=True):
            html = self.client.get(reverse("feed")).content.decode()
        self.assertEqual(html.count('<header class="site-header">'), 1)  # шапка одна, диагностика её разметку не трогает
