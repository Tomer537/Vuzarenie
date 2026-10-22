import re
import time

from django.core import mail
from django.test import TestCase
from django.urls import reverse

from . import verification
from .models import User

FORM = {
    "email": "Test@Mail.RU",
    "name": "Тестер",
    "password1": "Slozhnyi-parol-42",
    "password2": "Slozhnyi-parol-42",
    "consent": "on",
}


def code_from_mail(message):
    """В тестах письма не уходят, а копятся в mail.outbox — берём код из темы."""
    return re.search(r"\d{6}", message.subject).group()


class RegisterCodeTests(TestCase):
    def start(self, **extra):
        return self.client.post(reverse("register"), {**FORM, **extra})

    def test_form_sends_code_and_does_not_create_user(self):
        response = self.start()
        self.assertRedirects(response, reverse("register_confirm"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["Test@mail.ru"])  # домен в нижнем регистре
        self.assertFalse(User.objects.exists())

    def test_right_code_creates_user_and_logs_in(self):
        self.start(next="/podbor/")
        code = code_from_mail(mail.outbox[0])
        response = self.client.post(reverse("register_confirm"), {"code": code})
        self.assertRedirects(response, "/podbor/", fetch_redirect_response=False)
        user = User.objects.get()
        self.assertEqual(user.name, "Тестер")
        self.assertTrue(user.check_password(FORM["password1"]))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.id)
        self.assertNotIn(verification.registration.session_key, self.client.session)

    def test_wrong_code(self):
        self.start()
        response = self.client.post(reverse("register_confirm"), {"code": "abc"})
        self.assertContains(response, "Введите 6 цифр")
        right = code_from_mail(mail.outbox[0])
        wrong = "000000" if right != "000000" else "111111"
        response = self.client.post(reverse("register_confirm"), {"code": wrong})
        self.assertContains(response, "Осталось попыток: 4")
        self.assertFalse(User.objects.exists())

    def test_too_many_attempts_block_right_code(self):
        self.start()
        right = code_from_mail(mail.outbox[0])
        wrong = "000000" if right != "000000" else "111111"
        for _ in range(verification.MAX_ATTEMPTS):
            self.client.post(reverse("register_confirm"), {"code": wrong})
        response = self.client.post(reverse("register_confirm"), {"code": right})
        self.assertContains(response, "Слишком много попыток")
        self.assertFalse(User.objects.exists())

    def test_expired_code(self):
        self.start()
        session = self.client.session
        session[verification.registration.session_key]["expires_at"] = time.time() - 1
        session.save()
        response = self.client.post(reverse("register_confirm"), {"code": code_from_mail(mail.outbox[0])})
        self.assertContains(response, "Срок действия кода истёк")

    def test_resend_waits_a_minute_then_sends_new_code(self):
        self.start()
        self.client.post(reverse("register_resend"))
        self.assertEqual(len(mail.outbox), 1)  # слишком рано — не отправили

        session = self.client.session
        session[verification.registration.session_key]["sent_at"] -= verification.RESEND_INTERVAL
        session.save()
        self.client.post(reverse("register_resend"))
        self.assertEqual(len(mail.outbox), 2)

        new_code = code_from_mail(mail.outbox[1])
        response = self.client.post(reverse("register_confirm"), {"code": new_code})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.exists())

    def test_confirm_without_form_goes_back(self):
        response = self.client.get(reverse("register_confirm"))
        self.assertRedirects(response, reverse("register"))

    def test_email_taken_while_waiting(self):
        self.start()
        User.objects.create_user(email="test@mail.ru", password="x")
        response = self.client.post(reverse("register_confirm"), {"code": code_from_mail(mail.outbox[0])})
        self.assertRedirects(response, reverse("login"))
        self.assertEqual(User.objects.count(), 1)


class PasswordResetTests(TestCase):
    NEW = "Novyi-parol-2026"

    def setUp(self):
        self.user = User.objects.create_user(email="user@mail.ru", password="Staryi-parol-1")

    def request_code(self, email="user@mail.ru"):
        return self.client.post(reverse("password_reset"), {"email": email})

    def confirm(self, code, p1=None, p2=None):
        return self.client.post(reverse("password_reset_confirm"), {
            "code": code, "password1": p1 or self.NEW, "password2": p2 or p1 or self.NEW,
        })

    def test_right_code_changes_password_and_logs_in(self):
        response = self.request_code("USER@mail.ru")  # регистр не важен
        self.assertRedirects(response, reverse("password_reset_confirm"))
        self.assertEqual(mail.outbox[0].to, ["user@mail.ru"])
        response = self.confirm(code_from_mail(mail.outbox[0]))
        self.assertRedirects(response, reverse("profile"), fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.NEW))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.id)

    def test_unknown_email_looks_the_same_but_sends_nothing(self):
        response = self.request_code("nobody@mail.ru")
        self.assertRedirects(response, reverse("password_reset_confirm"))
        self.assertEqual(len(mail.outbox), 0)
        response = self.confirm("123456")
        self.assertEqual(response.status_code, 200)  # просто «неверный код»

    def test_wrong_code_keeps_old_password(self):
        self.request_code()
        right = code_from_mail(mail.outbox[0])
        response = self.confirm("000000" if right != "000000" else "111111")
        self.assertContains(response, "Осталось попыток")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Staryi-parol-1"))

    def test_weak_or_mismatched_password(self):
        self.request_code()
        code = code_from_mail(mail.outbox[0])
        self.assertContains(self.confirm(code, "12345678"), "field__error")
        self.assertContains(self.confirm(code, self.NEW, self.NEW + "x"), "Пароли не совпадают")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Staryi-parol-1"))

    def test_registration_code_does_not_work_for_reset(self):
        hash_reset = verification.password_reset._hash_code("user@mail.ru", "123456")
        hash_reg = verification.registration._hash_code("user@mail.ru", "123456")
        self.assertNotEqual(hash_reset, hash_reg)

    def test_login_page_has_link(self):
        self.assertContains(self.client.get(reverse("login")), reverse("password_reset"))


class ProfileSettingsTests(TestCase):
    PASSWORD = "Staryi-parol-1"

    def setUp(self):
        from apps.catalog.models import Direction, Program, University

        kfu = University.objects.create(name="Казанский университет", slug="kfu", city="Казань")
        # В списке городов — только города с программами (как в подборе и вузах)
        Program.objects.create(university=kfu, direction=Direction.objects.create(code="03.03.02", name="Физика"),
                               name="Физика")
        self.user = User.objects.create_user(email="user@mail.ru", password=self.PASSWORD, name="Аня")
        self.client.force_login(self.user)

    def test_settings_need_login(self):
        self.client.logout()
        response = self.client.get(reverse("profile_edit"))
        self.assertEqual(response.status_code, 302)

    def test_save_name_and_prefs(self):
        from apps.recs.models import UserPrefs

        response = self.client.post(reverse("profile_edit"), {
            "name": "Анна", "city": "Казань", "place": "budget", "max_fee": "",
        })
        self.assertRedirects(response, reverse("profile_edit"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.name, "Анна")
        prefs = UserPrefs.objects.get(user=self.user)
        self.assertEqual((prefs.city, prefs.place, prefs.max_fee), ("Казань", "budget", None))
        # Форма показывает сохранённое
        self.assertContains(self.client.get(reverse("profile_edit")), '<option value="Казань" selected>')

    def test_city_list_only_with_programs_keeps_saved_city(self):
        """Город без программ в списке не показываем; но если он уже сохранён — он в списке и выбран,
        форма сохраняется без ошибки и город не стирается."""
        from apps.catalog.models import University
        from apps.recs.models import UserPrefs
        from apps.recs.store import UserStore

        University.objects.create(name="Томский вуз", slug="tsu", city="Томск")  # программ нет
        University.objects.create(name="Самарский вуз", slug="ssu", city="Самара")  # программ нет
        html = self.client.get(reverse("profile_edit")).content.decode()
        self.assertIn('<option value="Казань">', html)
        self.assertNotIn('value="Томск"', html)
        self.assertNotIn('value="Самара"', html)

        UserStore(self.user).set_prefs(city="Томск")
        html = self.client.get(reverse("profile_edit")).content.decode()
        self.assertIn('<option value="Томск" selected>', html)
        self.assertNotIn('value="Самара"', html)
        response = self.client.post(reverse("profile_edit"), {"name": "Аня", "city": "Томск", "place": "any",
                                                              "max_fee": ""})
        self.assertRedirects(response, reverse("profile_edit"))
        self.assertEqual(UserPrefs.objects.get(user=self.user).city, "Томск")

    def test_unknown_city_rejected(self):
        response = self.client.post(reverse("profile_edit"), {"name": "Анна", "city": "Атлантида", "place": "any"})
        self.assertEqual(response.status_code, 200)

    def test_change_email_with_code(self):
        response = self.client.post(reverse("profile_email"), {"email": "new@mail.ru", "password": self.PASSWORD})
        self.assertRedirects(response, reverse("profile_email_confirm"))
        self.assertEqual(mail.outbox[0].to, ["new@mail.ru"])
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "user@mail.ru")  # пока код не введён — старая

        self.client.post(reverse("profile_email_confirm"), {"code": code_from_mail(mail.outbox[0])})
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "new@mail.ru")
        self.assertEqual(mail.outbox[-1].to, ["user@mail.ru"])  # уведомление на старую

    def test_change_email_checks(self):
        User.objects.create_user(email="taken@mail.ru", password="x")
        url = reverse("profile_email")
        self.assertContains(self.client.post(url, {"email": "new@mail.ru", "password": "wrong"}), "Неверный пароль")
        self.assertContains(self.client.post(url, {"email": "TAKEN@mail.ru", "password": self.PASSWORD}), "Эта почта уже используется. Укажите другую.")
        self.assertContains(self.client.post(url, {"email": "user@mail.ru", "password": self.PASSWORD}), "Эта почта уже указана в вашем аккаунте.")
        self.assertEqual(len(mail.outbox), 0)

    def test_change_password_keeps_session(self):
        new = "Novyi-parol-2026"
        response = self.client.post(reverse("profile_password"), {
            "old_password": self.PASSWORD, "new_password1": new, "new_password2": new,
        })
        self.assertRedirects(response, reverse("profile_edit"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new))
        self.assertEqual(self.client.get(reverse("profile")).status_code, 200)  # не выкинуло

    def test_delete_account(self):
        url = reverse("profile_delete")
        self.client.post(url, {"password": "wrong", "confirm": "on"})
        self.client.post(url, {"password": self.PASSWORD})  # без галочки
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

        response = self.client.post(url, {"password": self.PASSWORD, "confirm": "on"})
        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.assertNotIn("_auth_user_id", self.client.session)


class LegalPagesTests(TestCase):
    def test_legal_pages_open(self):
        for name in ("privacy", "terms", "consent", "about"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)


class FavoriteToggleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from apps.catalog.models import University

        cls.user = User.objects.create_user(email="like@example.com", password="pass12345")
        cls.uni = University.objects.create(name="Вуз", slug="uni", city="Москва")

    def test_fetch_returns_json_and_toggles(self):
        self.client.force_login(self.user)
        url = reverse("toggle_favorite", args=["uni"])
        first = self.client.post(url, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(first.json(), {"liked": True})
        self.assertTrue(self.user.favorites.filter(university=self.uni).exists())
        second = self.client.post(url, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(second.json(), {"liked": False})
        self.assertFalse(self.user.favorites.filter(university=self.uni).exists())

    def test_plain_post_still_redirects(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("toggle_favorite", args=["uni"]))
        self.assertEqual(response.status_code, 302)

    def test_on_sets_the_wanted_state(self):
        """like.js и форма шлют нужное состояние: повтор (страница «назад» со старым видом) не делает обратного."""
        self.client.force_login(self.user)
        url = reverse("toggle_favorite", args=["uni"])
        for on, liked in (("1", True), ("1", True), ("0", False), ("0", False)):
            self.assertEqual(self.client.post(url, {"on": on}, HTTP_X_REQUESTED_WITH="fetch").json(), {"liked": liked}, on)
            self.assertEqual(self.user.favorites.filter(university=self.uni).exists(), liked, on)
