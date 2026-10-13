import re
from datetime import timedelta
from unittest.mock import patch

import fakeredis
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import login_throttle, two_factor
from .models import TwoFactorChallenge, User


@override_settings(LOGIN_TRUST_PROXY=False)
class TwoFactorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(email="factor@example.com", password="Correct-password-42")

    def setUp(self):
        self.redis_patch = patch.object(login_throttle, "redis_client", return_value=fakeredis.FakeRedis())
        self.redis_patch.start()
        self.addCleanup(self.redis_patch.stop)

    def post(self, name, data=None, client=None):
        return (client or self.client).post(reverse(name), data or {})

    def code(self):
        return re.search(r"\d{6}", mail.outbox[-1].subject).group()

    def age(self):
        TwoFactorChallenge.objects.update(sent_at=timezone.now() - timedelta(seconds=61))

    def enable(self):
        self.client.force_login(self.user)
        self.post("profile_two_factor")
        self.post("profile_two_factor_confirm", {"code": self.code()})
        self.user.refresh_from_db()

    def begin_login(self, **extra):
        return self.post("login", {"username": self.user.email, "password": "Correct-password-42", **extra})

    def test_settings_offer_enable_and_do_not_send_on_get(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("profile_edit"))
        self.assertContains(response, "Подключить вход с кодом из письма")
        self.assertEqual(self.client.get(reverse("profile_two_factor")).status_code, 405)
        self.assertEqual(len(mail.outbox), 0)

    def test_enable_requires_email_code_and_keeps_verified_session(self):
        self.client.force_login(self.user)
        self.assertRedirects(self.post("profile_two_factor"), reverse("profile_two_factor_confirm"))
        self.user.refresh_from_db()
        self.assertFalse(self.user.two_factor_enabled)
        self.assertEqual(mail.outbox[-1].to, [self.user.email])
        self.assertIn("#0F0F0F", mail.outbox[-1].alternatives[0].content)
        self.assertNotEqual(TwoFactorChallenge.objects.get().code_hash, self.code())
        self.assertRedirects(self.post("profile_two_factor_confirm", {"code": self.code()}), reverse("profile_edit"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.two_factor_enabled)
        self.assertEqual(self.client.get(reverse("profile_edit")).status_code, 200)
        self.assertContains(self.client.get(reverse("profile_edit")), "Включён.")

    @override_settings(LOGIN_TRUST_PROXY=True)
    def test_settings_work_without_proxy_header_or_redis(self):
        self.client.force_login(self.user)
        with patch.object(login_throttle, "redis_client", side_effect=AssertionError("Settings must not use Redis")):
            self.assertRedirects(self.post("profile_two_factor"), reverse("profile_two_factor_confirm"))
            old = self.code()
            self.post("profile_two_factor_resend")
            self.assertEqual(len(mail.outbox), 1)  # account cooldown still applies
            self.age()
            with patch.object(two_factor.EmailCode, "_new_code", return_value="111111" if old != "111111" else "222222"):
                self.post("profile_two_factor_resend")
            self.assertEqual(len(mail.outbox), 2)
            self.assertRedirects(self.post("profile_two_factor_confirm", {"code": self.code()}), reverse("profile_edit"))
            self.user.refresh_from_db()
            self.assertTrue(self.user.two_factor_enabled)
            self.age()
            self.post("profile_two_factor")
            self.post("profile_two_factor_confirm", {"code": self.code()})
            self.user.refresh_from_db()
            self.assertFalse(self.user.two_factor_enabled)

    @override_settings(LOGIN_TRUST_PROXY=True)
    def test_settings_code_budget_still_blocks_without_login_gateway(self):
        self.client.force_login(self.user)
        with patch.object(login_throttle, "redis_client", side_effect=AssertionError("Settings must not use Redis")):
            self.post("profile_two_factor")
            correct = self.code()
            for _ in range(5):
                self.post("profile_two_factor_confirm", {"code": "invalid"})
            self.assertContains(self.post("profile_two_factor_confirm", {"code": correct}), "Слишком много попыток")
        self.user.refresh_from_db()
        self.assertFalse(self.user.two_factor_enabled)

    def test_enable_logs_out_other_existing_sessions(self):
        other = Client()
        other.force_login(self.user)
        self.enable()
        self.assertEqual(other.get(reverse("profile_edit")).status_code, 302)

    def test_invalid_code_does_not_enable(self):
        self.client.force_login(self.user)
        self.post("profile_two_factor")
        self.assertContains(self.post("profile_two_factor_confirm", {"code": "abcdef"}), "Введите 6 цифр")
        self.user.refresh_from_db()
        self.assertFalse(self.user.two_factor_enabled)
        self.assertEqual(TwoFactorChallenge.objects.get().attempts, 1)

    def test_disable_also_requires_email_code(self):
        self.enable()
        self.age()
        self.post("profile_two_factor")
        self.user.refresh_from_db()
        self.assertTrue(self.user.two_factor_enabled)
        self.post("profile_two_factor_confirm", {"code": self.code()})
        self.user.refresh_from_db()
        self.assertFalse(self.user.two_factor_enabled)
        self.assertEqual(self.client.get(reverse("profile_edit")).status_code, 200)

    def test_old_sessions_do_not_revive_after_disabling_two_factor(self):
        other = Client()
        other.force_login(self.user)
        self.enable()
        self.age()
        self.post("profile_two_factor")
        self.post("profile_two_factor_confirm", {"code": self.code()})
        self.assertEqual(other.get(reverse("profile_edit")).status_code, 302)

    def test_password_alone_does_not_login_or_emit_login_signal(self):
        self.enable()
        self.age()
        self.client.logout()
        with patch("django.contrib.auth.signals.user_logged_in.send") as signal:
            self.assertRedirects(self.begin_login(), reverse("login_two_factor"))
        signal.assert_not_called()
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get(reverse("profile_edit")).status_code, 302)
        self.assertEqual(len(mail.outbox), 2)

    def test_code_completes_login_and_preserves_safe_next(self):
        self.enable()
        self.age()
        self.client.logout()
        self.begin_login(next="/podbor/")
        self.assertRedirects(self.post("login_two_factor", {"code": self.code()}), "/podbor/", fetch_redirect_response=False)
        self.assertIn("_auth_user_id", self.client.session)
        self.assertTrue(TwoFactorChallenge.objects.get().consumed)
        self.assertNotIn(two_factor.SESSION_KEY, self.client.session)

    def test_wrong_password_does_not_send_code(self):
        self.enable()
        self.client.logout()
        response = self.post("login", {"username": self.user.email, "password": "wrong"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertNotIn(two_factor.SESSION_KEY, self.client.session)

    def test_users_without_two_factor_still_login_normally(self):
        self.assertEqual(self.begin_login().status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)
        self.assertEqual(len(mail.outbox), 0)

    def test_five_errors_block_even_correct_code_and_new_session_cannot_reset(self):
        self.enable()
        self.age()
        self.client.logout()
        self.begin_login()
        correct = self.code()
        for _ in range(5):
            self.post("login_two_factor", {"code": "invalid"})
        response = self.post("login_two_factor", {"code": correct})
        self.assertContains(response, "Слишком много попыток")
        other = Client()
        self.post("login", {"username": self.user.email, "password": "Correct-password-42"}, client=other)
        self.assertEqual(TwoFactorChallenge.objects.get().attempts, 5)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_expired_code_is_rejected(self):
        self.enable()
        self.age()
        self.client.logout()
        self.begin_login()
        TwoFactorChallenge.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertContains(self.post("login_two_factor", {"code": self.code()}), "Срок действия кода истёк")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_resend_cooldown_and_previous_code_invalidation(self):
        self.enable()
        self.age()
        self.client.logout()
        self.begin_login()
        old = self.code()
        self.post("login_two_factor_resend")
        self.assertEqual(len(mail.outbox), 2)
        self.age()
        with patch.object(two_factor.EmailCode, "_new_code", return_value="111111" if old != "111111" else "222222"):
            self.post("login_two_factor_resend")
        self.assertEqual(len(mail.outbox), 3)
        self.assertContains(self.post("login_two_factor", {"code": old}), "Неверный код")
        self.assertEqual(self.post("login_two_factor", {"code": self.code()}).status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)

    def test_challenge_is_single_use_across_sessions(self):
        self.enable()
        self.age()
        self.client.logout()
        self.begin_login()
        other = Client()
        self.post("login", {"username": self.user.email, "password": "Correct-password-42"}, client=other)
        correct = self.code()
        self.post("login_two_factor", {"code": correct})
        self.post("login_two_factor", {"code": correct}, client=other)
        self.assertNotIn("_auth_user_id", other.session)

    def test_password_or_email_change_invalidates_pending_login(self):
        self.enable()
        self.age()
        self.client.logout()
        self.begin_login()
        self.user.set_password("Changed-password-42")
        self.user.save()
        self.assertRedirects(self.post("login_two_factor", {"code": self.code()}), reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_disabled_or_deleted_account_cannot_complete_login(self):
        self.enable()
        self.age()
        self.client.logout()
        self.begin_login()
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.post("login_two_factor", {"code": self.code()}).status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_missing_challenge_and_other_sessions_cannot_complete(self):
        self.assertRedirects(self.client.get(reverse("login_two_factor")), reverse("login"))
        self.assertEqual(self.post("login_two_factor_resend").status_code, 302)
        self.enable()
        self.age()
        self.client.logout()
        self.begin_login()
        other = Client()
        self.post("login_two_factor", {"code": self.code()}, client=other)
        self.assertNotIn("_auth_user_id", other.session)

    def test_mail_failure_never_enables_or_logs_in(self):
        self.client.force_login(self.user)
        with patch.object(two_factor, "send_site_mail", side_effect=RuntimeError("SMTP down")):
            self.post("profile_two_factor")
        self.user.refresh_from_db()
        self.assertFalse(self.user.two_factor_enabled)
        self.assertTrue(TwoFactorChallenge.objects.get().consumed)
        self.assertNotIn(two_factor.SESSION_KEY, self.client.session)

    def test_login_mail_failure_never_authenticates(self):
        self.enable()
        self.age()
        self.client.logout()
        with patch.object(two_factor, "send_site_mail", side_effect=RuntimeError("SMTP down")):
            self.assertContains(self.begin_login(), "Не удалось отправить письмо")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertNotIn(two_factor.SESSION_KEY, self.client.session)

    def test_pending_login_invalidated_when_email_changes(self):
        self.enable()
        self.age()
        self.client.logout()
        self.begin_login()
        User.objects.filter(pk=self.user.pk).update(email="changed@example.com")
        self.assertRedirects(self.post("login_two_factor", {"code": self.code()}), reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_pending_login_invalidated_when_account_deleted(self):
        self.enable()
        self.age()
        self.client.logout()
        self.begin_login()
        self.user.delete()
        self.assertRedirects(self.post("login_two_factor", {"code": self.code()}), reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_enable_is_post_only_and_csrf_protected(self):
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.user)
        self.assertEqual(self.post("profile_two_factor", client=protected).status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

    def test_correct_password_after_fourteen_errors_can_still_complete_factor(self):
        self.enable()
        self.age()
        self.client.logout()
        for _ in range(14):
            self.post("login", {"username": self.user.email, "password": "wrong"})
        self.assertEqual(self.begin_login().status_code, 302)
        self.assertEqual(self.post("login_two_factor", {"code": self.code()}).status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)

    def test_no_external_redirect_after_code(self):
        self.enable()
        self.age()
        self.client.logout()
        self.begin_login(next="https://attacker.example/")
        self.assertRedirects(self.post("login_two_factor", {"code": self.code()}), reverse("profile"))

    def test_staff_can_access_admin_only_after_full_two_factor_login(self):
        User.objects.filter(pk=self.user.pk).update(is_staff=True)
        self.user.refresh_from_db()
        self.enable()
        self.age()
        self.client.logout()
        self.begin_login(next="/admin/")
        self.assertEqual(self.client.get("/admin/").status_code, 404)
        self.assertRedirects(self.post("login_two_factor", {"code": self.code()}), "/admin/")
        self.assertEqual(self.client.get("/admin/").status_code, 200)


class AdminAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(email="ordinary@example.com", password="x")
        cls.staff = User.objects.create_user(email="admin@example.com", password="x", is_staff=True)

    def test_guest_gets_404_including_without_slash_and_nested_admin(self):
        for path in ("/admin", "/admin/", "/admin/login/", "/admin/accounts/user/", "/admin/unknown/"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 404, path)
            self.assertContains(response, "Такой страницы нет", status_code=404)
        self.assertEqual(self.client.post("/admin/login/", {}).status_code, 404)

    def test_non_staff_gets_404(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get("/admin/").status_code, 404)

    def test_active_staff_can_access_admin(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        self.assertEqual(self.client.get("/admin").status_code, 301)

    def test_inactive_staff_gets_404(self):
        self.client.force_login(self.staff)
        User.objects.filter(pk=self.staff.pk).update(is_active=False)
        self.assertEqual(self.client.get("/admin/").status_code, 404)
