"""Где лежат «Мои интересы» и предпочтения: у вошедшего — в базе, у гостя — в сессии.

Остальной код берёт хранилище через get_store(request) и не знает, гость это или нет.
У обоих хранилищ одинаковые методы:
  get_all()                      → {"physics": {"state": "on", "source": "manual"}, …}
  set(area_code, state, source)  — записать область (code должен быть у InterestArea)
  delete(area_code)              — область снова нейтральная
  get_prefs()                    → {"city": "", "place": "any", "max_fee": None}
  set_prefs(city, place, max_fee)
  remember_quiz(type_scores)     — гость: запомнить тест для переноса при входе; у вошедшего ничего
"""
from apps.quiz.models import InterestArea

from .models import UserInterest, UserPrefs

INTERESTS_SESSION_KEY = "recs_interests"  # у гостя: {"physics": {"state": "on", "source": "manual"}, …}
PREFS_SESSION_KEY = "recs_prefs"          # у гостя: {"city": "", "place": "any", "max_fee": None}
QUIZ_SESSION_KEY = "recs_quiz"            # у гостя: проценты теста, пройденного в этой сессии

DEFAULT_PREFS = {"city": "", "place": UserPrefs.Place.ANY.value, "max_fee": None}


def get_store(request):
    if request.user.is_authenticated:
        return UserStore(request.user)
    return SessionStore(request.session)


def _check(state, source):
    if state not in UserInterest.State.values:
        raise ValueError(f"Неизвестное состояние интереса: {state!r}")
    if source not in UserInterest.Source.values:
        raise ValueError(f"Неизвестный источник интереса: {source!r}")


def _check_place(place):
    if place not in UserPrefs.Place.values:
        raise ValueError(f"Неизвестный тип мест: {place!r}")


class SessionStore:
    """Гость: всё в сессии. Чтобы Django сохранил сессию, словарь каждый раз кладём заново."""

    def __init__(self, session):
        self.session = session

    def get_all(self):
        return {code: dict(record) for code, record in self.session.get(INTERESTS_SESSION_KEY, {}).items()}

    def set(self, area_code, state, source):
        _check(state, source)
        data = self.get_all()
        data[area_code] = {"state": state, "source": source}
        self.session[INTERESTS_SESSION_KEY] = data

    def delete(self, area_code):
        data = self.get_all()
        if data.pop(area_code, None) is not None:
            self.session[INTERESTS_SESSION_KEY] = data

    def get_prefs(self):
        return {**DEFAULT_PREFS, **self.session.get(PREFS_SESSION_KEY, {})}

    def set_prefs(self, city="", place="any", max_fee=None):
        _check_place(place)
        self.session[PREFS_SESSION_KEY] = {"city": city, "place": place, "max_fee": max_fee}

    def remember_quiz(self, type_scores):
        """Гость прошёл тест: при входе он применится к профилю (interests.merge_session_into_user)."""
        self.session[QUIZ_SESSION_KEY] = type_scores


class UserStore:
    """Вошедший пользователь: UserInterest и UserPrefs в базе."""

    def __init__(self, user):
        self.user = user

    def get_all(self):
        rows = UserInterest.objects.filter(user=self.user).select_related("area")
        return {r.area.code: {"state": r.state, "source": r.source} for r in rows}

    def set(self, area_code, state, source):
        _check(state, source)
        area = InterestArea.objects.get(code=area_code)
        UserInterest.objects.update_or_create(
            user=self.user, area=area, defaults={"state": state, "source": source},
        )

    def delete(self, area_code):
        UserInterest.objects.filter(user=self.user, area__code=area_code).delete()

    def get_prefs(self):
        prefs = UserPrefs.objects.filter(user=self.user).first()
        if prefs is None:
            return dict(DEFAULT_PREFS)
        return {"city": prefs.city, "place": prefs.place, "max_fee": prefs.max_fee}

    def set_prefs(self, city="", place="any", max_fee=None):
        _check_place(place)
        UserPrefs.objects.update_or_create(
            user=self.user, defaults={"city": city, "place": place, "max_fee": max_fee},
        )

    def remember_quiz(self, type_scores):
        """У вошедшего тест уже в базе (QuizResult) — запоминать нечего."""
