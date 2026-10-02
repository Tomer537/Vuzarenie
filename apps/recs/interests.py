"""«Мои интересы»: как их меняют тест, форма подбора и вход на сайт (план, 3.3–3.5, 4.1).

Функции работают с хранилищем из store.py и не знают, гость это или нет.
request нужен только merge_session_into_user: там встречаются сессия и база.
"""
from statistics import median

from apps.quiz.models import InterestArea

from . import weights
from .models import UserInterest
from .store import DEFAULT_PREFS, INTERESTS_SESSION_KEY, PREFS_SESSION_KEY, SessionStore, UserStore

ON, OFF = UserInterest.State.ON, UserInterest.State.OFF
QUIZ, MANUAL = UserInterest.Source.QUIZ, UserInterest.Source.MANUAL


# ---------- Тест → сильные типы → области ----------

def strong_types(type_scores):
    """Сильные типы и сигнал каждого типа (план, 4.1).

    type_scores — проценты теста: {"artistic": 88, "realistic": 62, …}.
    Возвращает (strong, signal):
      strong — коды сильных типов от лучшего к худшему; пусто, если тест не пройден
               или сильных больше MAX_STRONG_TYPES (тест ничего не различает);
      signal — {код: от 0 до 1}, насколько тип выделяется над медианой.
    """
    if not type_scores:
        return [], {}
    best = max(type_scores.values())
    med = median(type_scores.values())
    spread = max(best - med, weights.TYPE_SIGNAL_MIN_SPREAD)
    signal = {code: min(max((s - med) / spread, 0.0), 1.0) for code, s in type_scores.items()}

    strong = [code for code, s in type_scores.items() if s >= best - weights.STRONG_TYPE_GAP]
    if len(strong) > weights.MAX_STRONG_TYPES:
        return [], signal
    strong.sort(key=lambda code: -type_scores[code])
    return strong, signal


def quiz_areas(type_scores):
    """Области, которые тест отмечает в «Моих интересах»: главный тип области — сильный.

    Та же функция даёт список областей на странице результата теста, чтобы они не расходились.
    Порядок: области более сильного типа выше, внутри типа — по названию.
    """
    strong, _ = strong_types(type_scores)
    areas = InterestArea.objects.filter(main_type__code__in=strong).select_related("main_type")
    return sorted(areas, key=lambda a: (strong.index(a.type_code), a.name))


def apply_quiz(store, type_scores):
    """Тест пройден (впервые или заново) — обновляем записи из теста (план, 3.3).

    Ручные записи не трогаем. Области сильных типов — on / quiz.
    Старые on / quiz, которые тест больше не поддерживает, удаляем.
    """
    wanted = {area.code for area in quiz_areas(type_scores)}
    current = store.get_all()
    for code in wanted | set(current):
        record = current.get(code)
        if record and record["source"] == MANUAL:
            continue
        if code in wanted:
            if record != {"state": ON, "source": QUIZ}:
                store.set(code, ON, QUIZ)
        elif record == {"state": ON, "source": QUIZ}:
            store.delete(code)


# ---------- Форма подбора ----------

def selected_codes(store, offered_codes):
    """Коды областей «on» — какие чипы отмечены по умолчанию.

    offered_codes — какие чипы вообще есть на странице (области, где есть программы).
    Область без программ в фильтр не попадает: иначе фильтр оставил бы ноль программ.
    """
    offered = list(offered_codes)
    current = store.get_all()
    return [code for code in offered if current.get(code, {}).get("state") == ON]


def save_selected(store, selected, offered_codes):
    """Человек нажал «Показать программы»: сравниваем отмеченные чипы с сохранёнными (план, 3.3).

    selected — отмеченные коды; offered_codes — все чипы на странице.
    Областей, которых нет среди чипов, не трогаем: человек их не видел и не мог снять.

      было          чип        стало
      нет записи    отмечен    on / manual
      on / quiz     отмечен    без изменений
      on / quiz     снят       off / manual  (тест больше не вернёт)
      on / manual   снят       запись удаляется
      off / manual  отмечен    on / manual
      off / manual  снят       без изменений
    """
    selected = set(selected)
    current = store.get_all()
    for code in offered_codes:
        record = current.get(code)
        checked = code in selected
        if record is None:
            if checked:
                store.set(code, ON, MANUAL)
        elif record["state"] == ON:
            if not checked:
                if record["source"] == QUIZ:
                    store.set(code, OFF, MANUAL)
                else:
                    store.delete(code)
        elif checked:  # off
            store.set(code, ON, MANUAL)


def differs_from_quiz(store):
    """Есть ли что сбрасывать: ручные записи или город, места, цена не по умолчанию."""
    manual = any(r["source"] == MANUAL for r in store.get_all().values())
    return manual or store.get_prefs() != DEFAULT_PREFS


def reset_to_quiz(store, type_scores):
    """«Сбросить фильтры» — вернуть к тесту, а не исключить всё.

    Удаляет все ручные записи (и on, и off), заново отмечает области по тесту
    (type_scores — последний результат или None) и очищает город, места и цену.
    """
    for code, record in store.get_all().items():
        if record["source"] == MANUAL:
            store.delete(code)
    apply_quiz(store, type_scores)
    store.set_prefs()


# ---------- Вход и регистрация ----------

def merge_session_into_user(request, user):
    """Гость вошёл или зарегистрировался: переносим интересы и предпочтения в базу (план, 3.5).

    Вызывается после переноса теста (сигналы quiz и podbor срабатывают раньше, см. settings).
      ручные записи из сессии — поверх базы (гость действовал позже);
      записи теста — заново из последнего результата теста пользователя;
      предпочтения из сессии — поверх базы, если гость их сохранял.
    После переноса ключи сессии удаляются.
    """
    guest = SessionStore(request.session)
    target = UserStore(user)

    for code, record in guest.get_all().items():
        if record["source"] == MANUAL and InterestArea.objects.filter(code=code).exists():
            target.set(code, record["state"], MANUAL)

    latest = user.quiz_results.first()
    if latest:
        apply_quiz(target, latest.scores)

    if PREFS_SESSION_KEY in request.session:
        target.set_prefs(**guest.get_prefs())

    request.session.pop(INTERESTS_SESSION_KEY, None)
    request.session.pop(PREFS_SESSION_KEY, None)
