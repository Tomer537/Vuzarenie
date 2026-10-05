"""«Мои интересы»: как их меняют тест, форма подбора и вход на сайт (план, 3.3–3.5, 4.1;
план адаптивного теста, 7.1).

Главное правило: интересы влияют на рекомендации ТОЛЬКО через отмеченные чипы («Мои интересы»).
Тест влияет только тем, что отмечает чипы; своего «теневого» веса у него нет.

Режим «все области» (prefs["all_areas"]): ни одного отмеченного чипа = «все области мне
одинаково интересны». Включается, когда сняли все чипы; выключается, когда отмечен чип,
пройден тест или нажато «Сбросить фильтры» (план, 3.3).

Функции работают с хранилищем из store.py и не знают, гость это или нет.
request нужен только merge_session_into_user: там встречаются сессия и база.
"""
from apps.quiz.models import InterestArea

from .models import UserInterest
from .store import (
    DEFAULT_PREFS, INTERESTS_SESSION_KEY, PREFS_SESSION_KEY, SessionStore, UserStore,
)

ON, OFF = UserInterest.State.ON, UserInterest.State.OFF
QUIZ, MANUAL = UserInterest.Source.QUIZ, UserInterest.Source.MANUAL


# ---------- Тест → сильные типы и подходящие области ----------
# Тест сам решает, какие типы сильные и какие области подходят (план адаптивного теста, 6.1, 7.1).
# Здесь только читаем result.top_types и result.top_areas — никакого пересчёта по процентам.
# result — QuizResult версии 2 (из базы или несохранённый, из сессии гостя) или None.

def strong_types(result):
    """Сильные типы теста, лучший первым. Нет теста или явного типа (unclear) — пусто."""
    return list(result.top_types) if result else []


def quiz_areas(result):
    """Области, которые тест отмечает в «Моих интересах», — result.top_areas, лучшая первой.

    Та же функция даёт список областей на странице результата теста, чтобы они не расходились.
    """
    codes = list(result.top_areas) if result else []
    areas = InterestArea.objects.filter(code__in=codes).select_related("main_type")
    return sorted(areas, key=lambda a: codes.index(a.code))


def replace_with_quiz(store, result):
    """Тест заменяет только свои отметки: записи quiz удаляются, ручные остаются.

    Подходящие области теста — on / quiz. Ручная on такой области остаётся как есть; ручная off
    («не моё») включается снова: тест прошли заново, и область опять в результате. Ручные off
    у других областей остаются. Режим «все области» выключается. Город, места, цена — как были.
    Явного типа нет (или теста нет) — удаляются только записи quiz, новых нет.
    """
    current = store.get_all()
    for code, record in current.items():
        if record["source"] == QUIZ:
            store.delete(code)
    for area in quiz_areas(result):
        if current.get(area.code) != {"state": ON, "source": MANUAL}:
            store.set(area.code, ON, QUIZ)
    store.set_all_areas(False)


def take_quiz(store, result):
    """Человек прошёл тест (сама страница теста): отметки прошлого теста заменяются новыми,
    ручной выбор остаётся (план, 3.3)."""
    replace_with_quiz(store, result)


def apply_quiz(store, result):
    """Тест поверх существующих записей — только для recs_backfill (у кого записей ещё нет):
    ручные не трогаем, подходящие области теста — on / quiz, старые on / quiz вне теста удаляем.
    """
    wanted = {area.code for area in quiz_areas(result)}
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
      on / quiz     снят       off / manual  (тест вернёт, только если при перепрохождении она снова в результате)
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


def differs_from_quiz(store, result):
    """Есть ли что сбрасывать: ручные записи, предпочтения не по умолчанию (в том числе режим
    «все области») или области теста уже не те, что дал бы тест."""
    current = store.get_all()
    if any(r["source"] == MANUAL for r in current.values()) or store.get_prefs() != DEFAULT_PREFS:
        return True
    from_quiz = {code for code, r in current.items() if r == {"state": ON, "source": QUIZ}}
    return from_quiz != {area.code for area in quiz_areas(result)}


def reset_to_quiz(store, result):
    """«Сбросить фильтры» — интересы ровно как дал тест: все записи, и ручные тоже, удаляются,
    дальше replace_with_quiz; город, места, цена по умолчанию. result — последний результат
    или None (тогда чипов нет). В отличие от теста, сброс ручной выбор не бережёт: это и есть его смысл.
    """
    for code in store.get_all():
        store.delete(code)
    replace_with_quiz(store, result)
    store.set_prefs()


# ---------- Вход и регистрация ----------

def merge_session_into_user(request, user):
    """Гость вошёл или зарегистрировался — перенос в базу (план, 3.5).

    Гость в этой сессии трогал интересы (прошёл тест, менял чипы, снял всё, сбросил) — его выбор
    переносится по тому же правилу, что тест (replace_with_quiz): записи quiz пользователя удаляются,
    ручные остаются; ручные записи гостя ложатся поверх (они свежее); записи quiz гостя (области
    его теста) — везде, кроме ручной on пользователя: ручная off пользователя включается. Режим «все области» — как у гостя; если гость снял все чипы
    (режим включён), записи пользователя удаляются все — это его явный выбор. Не трогал — у
    пользователя ничего не меняется. Признак «трогал»: каждое такое действие записывает режим
    в recs_prefs (ключ all_areas). Город, места, цена — только если гость их сам задавал.
    После переноса ключи сессии удаляются.
    """
    guest = SessionStore(request.session)
    target = UserStore(user)
    saved_prefs = request.session.get(PREFS_SESSION_KEY, {})  # только то, что гость задавал

    if "all_areas" in saved_prefs:
        current = target.get_all()
        for code, record in list(current.items()):
            if saved_prefs["all_areas"] or record["source"] == QUIZ:
                target.delete(code)
                current.pop(code)
        known = set(InterestArea.objects.values_list("code", flat=True))
        for code, record in guest.get_all().items():
            if code not in known:
                continue
            if record["source"] == MANUAL or current.get(code) != {"state": ON, "source": MANUAL}:
                target.set(code, record["state"], record["source"])
        target.set_all_areas(saved_prefs["all_areas"])

    if "city" in saved_prefs:
        prefs = guest.get_prefs()
        target.set_prefs(city=prefs["city"], place=prefs["place"], max_fee=prefs["max_fee"])

    for key in (INTERESTS_SESSION_KEY, PREFS_SESSION_KEY):
        request.session.pop(key, None)
