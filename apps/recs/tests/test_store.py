"""Хранилище интересов: python manage.py test apps.recs"""
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.backends.db import SessionStore as DjangoSession
from django.test import RequestFactory, TestCase

from apps.accounts.models import User
from apps.recs.models import UserInterest, UserPrefs
from apps.recs.store import (
    INTERESTS_SESSION_KEY, PREFS_SESSION_KEY, SessionStore, UserStore, get_store,
)


class StoreChecks:
    """Одни и те же проверки для гостя и для вошедшего: поведение должно совпадать."""

    fixtures = ["quiz"]  # 16 областей с кодами it, physics, design…

    def make_store(self):
        raise NotImplementedError

    def setUp(self):
        self.store = self.make_store()

    def test_empty_by_default(self):
        self.assertEqual(self.store.get_all(), {})

    def test_set_and_get(self):
        self.store.set("physics", "on", "manual")
        self.store.set("design", "off", "manual")
        self.assertEqual(self.store.get_all(), {
            "physics": {"state": "on", "source": "manual"},
            "design": {"state": "off", "source": "manual"},
        })

    def test_set_overwrites(self):
        self.store.set("design", "on", "quiz")
        self.store.set("design", "off", "manual")
        self.assertEqual(self.store.get_all(), {"design": {"state": "off", "source": "manual"}})

    def test_delete(self):
        self.store.set("physics", "on", "manual")
        self.store.delete("physics")
        self.store.delete("medicine")  # записи нет — не ошибка
        self.assertEqual(self.store.get_all(), {})

    def test_wrong_state_or_source(self):
        with self.assertRaises(ValueError):
            self.store.set("physics", "maybe", "manual")
        with self.assertRaises(ValueError):
            self.store.set("physics", "on", "friend")

    def test_prefs_default(self):
        self.assertEqual(self.store.get_prefs(), {"city": "", "place": "any", "max_fee": None, "all_areas": False})

    def test_set_prefs(self):
        self.store.set_prefs(city="Томск", place="budget", max_fee=200000)
        self.assertEqual(
            self.store.get_prefs(), {"city": "Томск", "place": "budget", "max_fee": 200000, "all_areas": False},
        )
        self.store.set_prefs()  # сброс к «любой город, бюджет и платное»
        self.assertEqual(self.store.get_prefs(), {"city": "", "place": "any", "max_fee": None, "all_areas": False})

    def test_all_areas_separate_from_prefs(self):
        self.store.set_prefs(city="Томск")
        self.store.set_all_areas(True)
        self.assertEqual(self.store.get_prefs(), {"city": "Томск", "place": "any", "max_fee": None, "all_areas": True})
        self.store.set_prefs(city="Казань")  # город меняется, режим остаётся
        self.assertTrue(self.store.get_prefs()["all_areas"])
        self.store.set_all_areas(False)
        self.assertEqual(self.store.get_prefs()["city"], "Казань")

    def test_wrong_place(self):
        with self.assertRaises(ValueError):
            self.store.set_prefs(place="free")


class SessionStoreTests(StoreChecks, TestCase):
    def make_store(self):
        self.session = DjangoSession()
        return SessionStore(self.session)

    def test_saved_in_session(self):
        self.store.set("physics", "on", "manual")
        self.store.set_prefs(city="Казань")
        self.assertTrue(self.session.modified)  # иначе Django не сохранит сессию
        self.assertEqual(self.session[INTERESTS_SESSION_KEY], {"physics": {"state": "on", "source": "manual"}})
        self.assertEqual(self.session[PREFS_SESSION_KEY]["city"], "Казань")

    def test_nothing_in_database(self):
        self.store.set("physics", "on", "manual")
        self.store.set_prefs(city="Казань")
        self.assertFalse(UserInterest.objects.exists())
        self.assertFalse(UserPrefs.objects.exists())


class UserStoreTests(StoreChecks, TestCase):
    def make_store(self):
        self.user = User.objects.create_user(email="u@example.com", password="pass12345")
        return UserStore(self.user)

    def test_saved_in_database(self):
        self.store.set("physics", "on", "quiz")
        self.store.set("physics", "on", "manual")  # та же область — одна запись
        self.store.set_prefs(city="Казань")
        self.store.set_prefs(city="Томск")
        interest = UserInterest.objects.get(user=self.user)
        self.assertEqual((interest.area.code, interest.state, interest.source), ("physics", "on", "manual"))
        self.assertEqual(UserPrefs.objects.get(user=self.user).city, "Томск")

    def test_users_do_not_mix(self):
        other = UserStore(User.objects.create_user(email="o@example.com", password="pass12345"))
        other.set("design", "on", "manual")
        other.set_prefs(city="Казань")
        self.assertEqual(self.store.get_all(), {})
        self.assertEqual(self.store.get_prefs()["city"], "")


class GetStoreTests(TestCase):
    def test_guest_gets_session_and_user_gets_database(self):
        request = RequestFactory().get("/")
        request.session = DjangoSession()
        request.user = AnonymousUser()
        self.assertIsInstance(get_store(request), SessionStore)

        request.user = User.objects.create_user(email="u@example.com", password="pass12345")
        self.assertIsInstance(get_store(request), UserStore)
