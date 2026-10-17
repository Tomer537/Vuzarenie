import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import fakeredis
import redis
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse

from apps.catalog.models import University
from . import login_throttle as throttle
from .models import User


@override_settings(LOGIN_TRUST_PROXY=False)
class LoginSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Подвал страницы входа показывает год проходных (кэш на час): прогреваем, чтобы «без запросов к базе»
        # проверяло вход, а не подвал
        from apps.scores.services import latest_year
        latest_year()
        cls.user = User.objects.create_user(
            email="login@example.com", password="Correct-password-42",
        )
        cls.staff = User.objects.create_superuser(
            email="staff@example.com", password="Correct-password-42",
        )

    def setUp(self):
        self.redis = fakeredis.FakeRedis()
        self.client_patch = patch.object(throttle, "redis_client", return_value=self.redis)
        self.client_patch.start()
        self.addCleanup(self.client_patch.stop)

    def post(self, password="wrong", client=None, email=None, path=None, **headers):
        return (client or self.client).post(
            path or reverse("login"),
            {"username": email or self.user.email, "password": password},
            **headers,
        )

    def key(self, address="127.0.0.1"):
        return throttle.client_key(RequestFactory().post("/login/", REMOTE_ADDR=address))

    def reserve(self, token, key=None):
        key = key or self.key()
        return self.redis.eval(
            throttle.RESERVE, 2, key, key + ":pending", token,
            throttle.LIMIT, throttle.LEASE,
        )

    def finish(self, token, success=False):
        key = self.key()
        self.redis.eval(
            throttle.FINISH, 2, key, key + ":pending", token,
            int(success), throttle.LIMIT, throttle.WINDOW,
        )

    def block(self):
        for _ in range(15):
            self.assertEqual(self.post().status_code, 200)

    def test_fifteenth_error_blocks_correct_password_without_database_or_hashing(self):
        self.block()
        with self.assertNumQueries(0), patch.object(User, "check_password") as check:
            response = self.post("Correct-password-42")
        self.assertEqual(response.status_code, 429)
        self.assertGreaterEqual(int(response["Retry-After"]), 1790)
        check.assert_not_called()
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_too_many_attempts_page_on_paper_same_status(self):
        """429 «Слишком много попыток входа» — страница на бумаге, как вход без Redis (PROMPT 6.9): тот же текст,
        код и заголовки, шапка и подвал base.html, «На главную»; к базе не обращаемся."""
        self.block()
        with self.assertNumQueries(0):
            response = self.post("Correct-password-42")
        self.assertEqual(response.status_code, 429)
        self.assertGreaterEqual(int(response["Retry-After"]), 1790)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertTrue(response["Content-Type"].startswith("text/html"))
        html = response.content.decode()
        self.assertIn('<p class="label">Аккаунт</p>', html)
        self.assertIn('<h1 class="big" id="sheet-title">Слишком много попыток входа</h1>', html)
        self.assertIn('<p class="comp sheet__lead">Попробуйте через 30 мин.</p>', html)
        self.assertIn('class="btn">На главную</a>', html)
        self.assertIn('class="site-header"', html)
        self.assertIn('class="site-footer"', html)

    def test_cookie_reset_email_change_and_forwarded_header_do_not_bypass(self):
        self.block()
        response = self.post(
            client=Client(), email="other@example.com",
            HTTP_X_FORWARDED_FOR="203.0.113.9", HTTP_X_LOGIN_CLIENT_IP="203.0.113.9",
        )
        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.post(REMOTE_ADDR="203.0.113.9").status_code, 200)

    def test_admin_uses_same_ip_budget(self):
        self.block()
        self.client.force_login(self.staff)
        response = self.post(
            "Correct-password-42", email=self.staff.email, path=reverse("admin:login"),
        )
        self.assertEqual(response.status_code, 429)

    def test_admin_errors_also_count(self):
        self.client.force_login(self.staff)
        for _ in range(15):
            self.assertEqual(self.post(path=reverse("admin:login")).status_code, 200)
        self.assertEqual(self.post().status_code, 429)

    def test_success_resets_errors_before_limit(self):
        for _ in range(14):
            self.post()
        response = self.post("Correct-password-42")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.redis.hget(self.key(), "failures"), b"0")
        self.assertIn("_auth_user_id", self.client.session)

    def test_expired_block_allows_login(self):
        self.block()
        later = time.time() + throttle.WINDOW + 1
        with patch("time.time", return_value=later):
            self.assertEqual(self.post("Correct-password-42").status_code, 302)

    def test_blocked_requests_do_not_extend_lock(self):
        self.block()
        later = time.time() + 600
        with patch("time.time", return_value=later):
            response = self.post()
            self.assertEqual(response.status_code, 429)
            self.assertLessEqual(int(response["Retry-After"]), 1200)

    def test_parallel_attempts_cannot_overdraw_password_budget(self):
        with ThreadPoolExecutor(max_workers=20) as pool:
            waits = list(pool.map(lambda i: self.reserve(str(i)), range(40)))
        self.assertEqual(waits.count(0), 15)
        self.assertEqual(waits.count(1), 25)
        for i, wait in enumerate(waits):
            if wait == 0:
                self.finish(str(i))
        self.assertGreaterEqual(self.reserve("next"), 1790)

    def test_abandoned_requests_release_slots(self):
        for i in range(15):
            self.assertEqual(self.reserve(str(i)), 0)
        self.assertEqual(self.reserve("busy"), 1)
        later = time.time() + throttle.LEASE + 1
        with patch("time.time", return_value=later):
            self.assertEqual(self.reserve("recovered"), 0)

    def test_expired_reservation_cannot_modify_new_budget(self):
        self.assertEqual(self.reserve("old"), 0)
        later = time.time() + throttle.LEASE + 1
        with patch("time.time", return_value=later):
            self.assertEqual(self.reserve("new"), 0)
            self.finish("old")
            self.assertIsNone(self.redis.hget(self.key(), "failures"))
            self.assertEqual(self.redis.zcard(self.key() + ":pending"), 1)

    def test_redis_failure_refuses_login_without_password_check(self):
        with patch.object(self.redis, "eval", side_effect=redis.ConnectionError), \
                patch.object(User, "check_password") as check, self.assertNumQueries(0):
            response = self.post("Correct-password-42")
        self.assertEqual(response.status_code, 503)
        check.assert_not_called()

    def test_redis_failure_page_on_paper_same_status(self):
        """Вход недоступен — страница сайта на бумаге (PROMPT 6.9): тот же текст, код 503 и заголовки,
        шапка и подвал base.html, «На главную»; к базе не обращаемся (год подвала — из кэша)."""
        with patch.object(self.redis, "eval", side_effect=redis.ConnectionError), self.assertNumQueries(0):
            response = self.post("Correct-password-42")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response["Retry-After"], "60")
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertTrue(response["Content-Type"].startswith("text/html"))
        html = response.content.decode()
        self.assertIn('<p class="label">Аккаунт</p>', html)
        self.assertIn('<h1 class="big" id="sheet-title">Вход временно недоступен</h1>', html)
        self.assertIn('<p class="comp sheet__lead">Попробуйте через минуту.</p>', html)
        self.assertIn('class="btn">На главную</a>', html)
        self.assertIn('class="site-header"', html)
        self.assertIn('class="site-footer"', html)

    def test_redis_finish_failure_does_not_return_login_cookie(self):
        original = self.redis.eval

        def fail_finish(script, *args):
            if script == throttle.FINISH:
                raise redis.ConnectionError
            return original(script, *args)

        with patch.object(self.redis, "eval", side_effect=fail_finish):
            response = self.post("Correct-password-42")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("sessionid", response.cookies)

    def test_get_login_and_other_pages_do_not_use_redis(self):
        with patch.object(self.redis, "eval", side_effect=AssertionError("Unexpected Redis call")):
            self.assertEqual(self.client.get(reverse("login")).status_code, 200)
            self.assertEqual(self.client.get(reverse("privacy")).status_code, 200)

    @override_settings(LOGIN_TRUST_PROXY=True)
    def test_proxy_uses_only_dedicated_overwritten_header(self):
        factory = RequestFactory()
        first = factory.post("/login/", HTTP_X_LOGIN_CLIENT_IP="203.0.113.1")
        second = factory.post(
            "/login/", HTTP_X_LOGIN_CLIENT_IP="203.0.113.1",
            HTTP_X_FORWARDED_FOR="203.0.113.2",
        )
        self.assertEqual(throttle.client_key(first), throttle.client_key(second))
        self.assertIsNone(throttle.client_key(factory.post("/login/")))

    def test_ipv4_mapped_ipv6_cannot_get_separate_budget(self):
        self.assertEqual(self.key("203.0.113.1"), self.key("::ffff:203.0.113.1"))

    def test_sql_payload_cannot_authenticate_or_change_users(self):
        before = User.objects.count()
        payload = "' OR 1=1; DROP TABLE accounts_user; --"
        response = self.post(payload, email=payload)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(User.objects.count(), before)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Correct-password-42"))

    def test_user_and_catalog_filter_payloads_are_sql_parameters(self):
        payload = "' OR 1=1; DROP TABLE accounts_user; --"
        for queryset in (
            User.objects.filter(email=payload),
            User.objects.filter(email__iexact=payload),
            University.objects.filter(city=payload),
        ):
            sql, params = queryset.query.sql_with_params()
            self.assertNotIn(payload, sql)
            # SQLite's iexact uses LIKE and also escapes wildcard characters.
            self.assertIn(payload, [p.replace("\\_", "_") for p in params])
            self.assertFalse(queryset.exists())
