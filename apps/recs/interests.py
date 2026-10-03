"""«Мои интересы»: как их меняют тест, форма подбора и вход на сайт (план, 3.3–3.5, 4.1).

Главное правило: интересы влияют на рекомендации ТОЛЬКО через отмеченные чипы («Мои интересы»).
Тест влияет только тем, что отмечает чипы; своего «теневого» веса у него нет.

Режим «все области» (prefs["all_areas"]): ни одного отмеченного чипа = «все области мне
одинаково интересны». Включается, когда сняли все чипы; выключается, когда отмечен чип,
пройден тест или нажато «Сбросить фильтры» (план, 3.3).

Функции работают с хранилищем из store.py и не знают, гость это или нет.
request нужен только merge_session_into_user: там встречаются сессия и база.
"""
from apps.quiz.models import InterestArea

from . import weights
from .models import UserInterest
from .store import (
    DEFAULT_PREFS, INTERESTS_SESSION_KEY, PREFS_SESSION_KEY, SessionStore, UserStore,
)

ON, OFF = UserInterest.State.ON, UserInterest.State.OFF
QUIZ, MANUAL = UserInterest.Source.QUIZ, UserInterest.Source.MANUAL


# ---------- Тест → сильные типы → области ----------

def strong_types(type_scores):
    """Сильные типы — по ним тест решает, какие чипы отметить (план, 4.1).

    type_scores — проценты теста: {"artistic": 88, "realistic": 62, …}.
    Возвращает коды сильных типов от лучшего к худшему: процент не ниже «лучший − 15».
    Пусто, если тест не пройден или сильных больше MAX_STRONG_TYPES (тест ничего не различает).
    """
    if not type_scores:
        return []
    best = max(type_scores.values())
    strong = [code for code, s in type_scores.items() if s >= best - weights.STRONG_TYPE_GAP]
    if len(strong) > weights.MAX_STRONG_TYPES:
        return []
    return sorted(strong, key=lambda code: -type_scores[code])


def quiz_areas(type_scores):
    """Области, которые тест отмечает в «Моих интересах»: главный тип области — сильный.

    Та же функция даёт список областей на странице результата теста, чтобы они не расходились.
    Порядок: области более сильного типа выше, внутри типа — по названию.
    """
    strong = strong_types(type_scores)
    areas = InterestArea.objects.filter(main_type__code__in=strong).select_related("main_type")
    return sorted(areas, key=lambda a: (strong.index(a.type_code), a.name))


def replace_with_quiz(store, type_scores):
    """Интересы — ровно как дал тест: все записи (on и off, quiz и manual) удаляются,
    области сильных типов — on / quiz, режим «все области» выключается. Город, места, цена — как были.

    Сильных типов нет (или теста нет) — чипов нет, интересы не учитываются.
    Общая часть take_quiz и reset_to_quiz.
    """
    for code in store.get_all():
        store.delete(code)
    for area in quiz_areas(type_scores):
        store.set(area.code, ON, QUIZ)
    store.set_all_areas(False)


def take_quiz(store, type_scores):
    """Человек прошёл тест (сама страница теста): тест заменяет интересы, а не добавляется поверх."""
    replace_with_quiz(store, type_scores)


def apply_quiz(store, type_scores):
    """Тест поверх существующих записей — только для recs_backfill (у кого записей ещё нет):
    ручные не трогаем, области сильных типов — on / quiz, старые on / quiz вне теста удаляем.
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

    Ни одного чипа — режим «все области»: удаляются ВСЕ записи (и on, и off — снятый чип
    не показывает «исключено», а невидимое опускание областей при пустых чипах непонятно).
    Отмечен хотя бы один чип — режим выключается и работает таблица.
    """
    selected = set(selected)
    current = store.get_all()
    if not selected:
        for code in current:
            store.delete(code)
        store.set_all_areas(True)
        return
    store.set_all_areas(False)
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


def differs_from_quiz(store, type_scores):
    """Есть ли что сбрасывать: ручные записи, предпочтения не по умолчанию (в том числе режим
    «все области») или области теста уже не те, что дал бы тест."""
    current = store.get_all()
    if any(r["source"] == MANUAL for r in current.values()) or store.get_prefs() != DEFAULT_PREFS:
        return True
    from_quiz = {code for code, r in current.items() if r == {"state": ON, "source": QUIZ}}
    return from_quiz != {area.code for area in quiz_areas(type_scores)}


def reset_to_quiz(store, type_scores):
    """«Сбросить фильтры» — интересы как после теста (replace_with_quiz) и город, места, цена
    по умолчанию. type_scores — последний результат или None (тогда чипов нет).
    """
    replace_with_quiz(store, type_scores)
    store.set_prefs()


# ---------- Вход и регистрация ----------

def merge_session_into_user(request, user):
    """Гость вошёл или зарегистрировался — перенос в базу (план, 3.5).

    Гость в этой сессии трогал интересы (прошёл тест, менял чипы, снял всё, сбросил) —
    у пользователя интересы становятся ровно такими же, как у гостя: записи пользователя
    удаляются, записи гостя копируются, режим «все области» — как у гостя. Гость видел именно
    этот набор и с ним работал. Не трогал — у пользователя ничего не меняется.
    Признак «трогал»: каждое такое действие записывает режим в recs_prefs (ключ all_areas).
    Город, места, цена — только если гость их сам задавал. После переноса ключи сессии удаляются.
    """
    guest = SessionStore(request.session)
    target = UserStore(user)
    saved_prefs = request.session.get(PREFS_SESSION_KEY, {})  # только то, что гость задавал

    if "all_areas" in saved_prefs:
        for code in target.get_all():
            target.delete(code)
        for code, record in guest.get_all().items():
            if InterestArea.objects.filter(code=code).exists():
                target.set(code, record["state"], record["source"])
        target.set_all_areas(saved_prefs["all_areas"])

    if "city" in saved_prefs:
        prefs = guest.get_prefs()
        target.set_prefs(city=prefs["city"], place=prefs["place"], max_fee=prefs["max_fee"])

    for key in (INTERESTS_SESSION_KEY, PREFS_SESSION_KEY):
        request.session.pop(key, None)
