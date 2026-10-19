"""Подбор программ по баллам ЕГЭ, интересам, городу и цене.

Главный вопрос пользователя — «куда я пройду и что мне подходит», поэтому
единица подбора — программа, а не вуз. Каждая программа попадает в группу:
  safe  — надёжно: сумма заметно выше проходного;
  real  — реально: около проходного;
  dream — мечта: немного не хватает;
  low   — не хватает много (в подборе не показываем, только считаем);
  dvi   — с ДВИ: ЕГЭ хватает, чтобы дойти до проходного с испытанием вуза — пишем, на сколько
          его нужно сдать (item["dvi"]); если не хватит даже 100 за ДВИ — low;
          если одних ЕГЭ уже хватает до проходного — safe (ДВИ достаточно сдать на минимум);
  unknown — шансы не посчитать (нет проходных, не указаны предметы);
  unfit — не подходят предметы (нет нужного ЕГЭ или балл ниже минимума вуза).

Тип мест при «любых местах»: бюджет первым, если он достижим (safe / real / dream); иначе лучшая группа
из бюджета и платного, при равных — бюджет. place="budget" / "paid" и потолок цены это не меняют.

Функции без request (кроме get_exams/save_exams) — их легко проверять тестами.
"""
from apps.catalog.models import Program
from apps.quiz import services as quiz_services
from apps.scores.models import Subject
from apps.scores.services import MINI, score_chart

# Границы групп: разница «сумма пользователя − проходной балл»
SAFE_MARGIN = 10    # от +10 и выше — надёжно
REAL_MARGIN = -5    # от −5 до +9 — реально
DREAM_MARGIN = -20  # от −20 до −6 — мечта; ниже — не показываем
DVI_MAX = 100       # максимум за одно испытание вуза (ДВИ)

GROUPS = [
    ("safe", "Надёжно", "Ваши баллы заметно выше проходного прошлого года."),
    ("real", "Реально", "Ваши баллы близки к проходному прошлого года. Поступление не гарантировано."),
    ("dvi", "С ДВИ", "Нужно сдать дополнительное испытание вуза (ДВИ). Нужный балл рассчитан по проходному прошлого года."),
    ("dream", "Мечта", "Ваши баллы немного ниже проходного прошлого года."),
]
GROUP_RANK = {"safe": 0, "real": 1, "dream": 2, "low": 3}
# «Бюджет и платное»: группу определяет бюджет, если у него есть проходной; шанс на платное — отдельным фактом в строке
PAID_CHANCE_WORDS = {"safe": "надёжно", "real": "реально", "dream": "мечта"}
PLACE_LABELS = {"budget": "бюджет", "paid": "платное"}

MAX_BONUS = 10
MAX_UNIVERSITIES = 5  # подать документы можно не больше чем в 5 вузов
EXAMS_SESSION_KEY = "exam_scores"  # у гостя: {"scores": {"math": 82, …}, "bonus": 0, "is_estimate": True}


# ---------- Баллы ЕГЭ пользователя ----------

def empty_exams():
    return {"scores": {}, "bonus": 0, "is_estimate": True}


def get_exams(request):
    """Баллы ЕГЭ: у вошедшего — из базы, у гостя — из сессии.

    Возвращает {"scores": {"math": 82, "russian": 90}, "bonus": 5, "is_estimate": True}.
    """
    if request.user.is_authenticated:
        return user_exams(request.user)
    return {**empty_exams(), **request.session.get(EXAMS_SESSION_KEY, {})}


def user_exams(user):
    """Баллы ЕГЭ вошедшего пользователя из базы (без request — для команд и тестов)."""
    rows = list(user.exam_scores.select_related("subject"))
    return {
        "scores": {r.subject.code: r.score for r in rows},
        "bonus": user.bonus_points,
        "is_estimate": any(r.is_estimate for r in rows) if rows else True,
    }


def save_exams(request, scores, bonus=0, is_estimate=True):
    """Сохраняет баллы. scores — {код предмета: балл}; предметов, которых нет в scores, больше нет."""
    if request.user.is_authenticated:
        save_user_exams(request.user, scores, bonus, is_estimate)
    else:
        request.session[EXAMS_SESSION_KEY] = {"scores": scores, "bonus": bonus, "is_estimate": is_estimate}


def save_user_exams(user, scores, bonus=0, is_estimate=True):
    from .models import ExamScore

    subjects = {s.code: s for s in Subject.objects.filter(code__in=scores, is_ege=True)}
    for code, score in scores.items():
        if code in subjects:
            ExamScore.objects.update_or_create(
                user=user, subject=subjects[code],
                defaults={"score": score, "is_estimate": is_estimate},
            )
    user.exam_scores.exclude(subject__code__in=list(subjects)).delete()
    user.bonus_points = bonus
    user.save(update_fields=["bonus_points"])


def exams_list(exams):
    """Баллы для показа: [{"code", "name", "score"}, …] в порядке предметов + сумма."""
    names = dict(Subject.objects.filter(is_ege=True).values_list("code", "name"))
    order = list(Subject.objects.filter(is_ege=True).values_list("code", flat=True))
    rows = [
        {"code": code, "name": names[code], "score": exams["scores"][code]}
        for code in order if code in exams["scores"]
    ]
    return rows


def best_three_sum(exams):
    """Сумма трёх лучших результатов ЕГЭ — «для суммы 286» во фразе подбора и «лучшая сумма трёх» в профиле
    (docs/redesign-v5/PROMPT.md, 8). Не exams_total: тот складывает все предметы. Без достижений.
    Баллов нет — None."""
    scores = sorted(exams.get("scores", {}).values(), reverse=True)
    return sum(scores[:3]) if scores else None


# ---------- Расчёт по одной программе ----------

def exam_total(program_subjects, exams):
    """Сумма баллов пользователя для программы.

    program_subjects — ProgramSubject программы (с select_related("subject")).
    Возвращает {"total", "used", "problem", "short", "status"}:
      status "ok"      — всё есть, total посчитан;
      status "unfit"   — нет нужного предмета или балл ниже минимума (problem — почему);
      status "unknown" — посчитать нельзя: предметы не указаны или нужно испытание вуза;
      used — [{"name", "score"}, …] — какие предметы вошли в сумму;
      dvi  — испытания вуза (ДВИ): [{"name", "min_score"}, …]; сумма ЕГЭ при этом посчитана,
             а сколько нужно за ДВИ — считает evaluate() по проходному (dvi_need);
      short — та же причина в одну короткую строку для списка («Нужен ЕГЭ: Физика»), собранная из данных
              предметов, а не обрезкой problem; None, если причины нет (status "ok").
    """
    user = exams["scores"]
    result = {"total": None, "used": [], "problem": None, "short": None, "status": "unknown", "dvi": []}
    if not user:
        result["problem"] = "Введите баллы ЕГЭ, чтобы посчитать шансы"
        result["short"] = "Введите баллы ЕГЭ"
        return result
    if not program_subjects:
        result["problem"] = "Вуз ещё не указал предметы для поступления"
        result["short"] = "Предметы не указаны"
        return result

    required, groups, extra = [], {}, []
    for ps in program_subjects:
        if not ps.subject.is_ege:
            extra.append({"code": ps.subject.code, "name": ps.subject.name.lower(), "min_score": ps.min_score})
        elif ps.choice_group is None:
            required.append(ps)
        else:
            groups.setdefault(ps.choice_group, []).append(ps)

    used = []
    for ps in required:
        score = user.get(ps.subject.code)
        if score is None:
            return {**result, "status": "unfit", "problem": f"Нужен ЕГЭ: {ps.subject.name}",
                    "short": f"Нужен ЕГЭ: {ps.subject.name}"}
        if ps.min_score and score < ps.min_score:
            return {**result, "status": "unfit",
                    "problem": f"{ps.subject.name}: {score} — ниже минимума вуза ({ps.min_score})",
                    "short": f"{ps.subject.name}: ниже минимума {ps.min_score}"}
        used.append({"name": ps.subject.name, "score": score})

    for options in groups.values():
        fitting = [
            (user[ps.subject.code], ps) for ps in options
            if ps.subject.code in user and user[ps.subject.code] >= (ps.min_score or 0)
        ]
        if not fitting:
            names = ", ".join(ps.subject.name for ps in options)
            # Два предмета — называем («Нужен ЕГЭ: Физика или информатика»), больше — просто «один из»
            short = ("Нужен ЕГЭ: " + " или ".join([options[0].subject.name] + [o.subject.name.lower() for o in options[1:]])
                     if len(options) <= 2 else "Нужен один из ЕГЭ")
            return {**result, "status": "unfit", "problem": f"Нужен один из ЕГЭ: {names}", "short": short}
        score, best = max(fitting, key=lambda item: item[0])
        used.append({"name": best.subject.name, "score": score})

    total = sum(u["score"] for u in used) + exams.get("bonus", 0)
    if extra:
        # С проходным напрямую не сравниваем: в нём есть баллы за ДВИ. Вместо шанса evaluate()
        # посчитает, на сколько нужно сдать ДВИ.
        names = ", ".join(e["name"] for e in extra)
        return {"total": total, "used": used, "status": "unknown", "dvi": extra, "short": "Нужно ДВИ",
                "problem": f"Нужно ещё испытание вуза ({names}) — проходных баллов нет, сколько за него нужно — не посчитать"}
    return {"total": total, "used": used, "problem": None, "short": None, "status": "ok", "dvi": []}


def dvi_need(total, dvi, info):
    """Сколько нужно набрать за ДВИ, чтобы вместе с ЕГЭ дойти до проходного одного типа мест.

    total — сумма ЕГЭ с достижениями; dvi — [{"name", "min_score"}, …] из exam_total;
    info — place_info() с проходным. Возвращает словарь или None, если проходного нет:
      need     — сколько баллов за ДВИ (в сумме, если испытаний несколько), не меньше минимума вуза;
      minimum  — минимум вуза за ДВИ (сумма min_score, 0 если не указан);
      max      — максимум за все ДВИ (DVI_MAX на каждое);
      enough   — ЕГЭ уже хватает: ДВИ достаточно сдать на минимум;
      possible — можно ли дойти до проходного даже со 100 за ДВИ;
      reserve  — запас на рост проходного (0, если проходной не растёт каждый год);
      ege_gap  — сколько ЕГЭ не хватает до цели без ДВИ (≤ 0 — одних ЕГЭ уже хватает).

    Если проходной рос каждый год — целимся выше прошлогоднего на средний рост за год
    (округляем вверх). Если снижался или скакал — по проходному прошлого года.
    """
    if not info or info["score"] is None or total is None:
        return None
    minimum = sum(d["min_score"] or 0 for d in dvi)
    reserve = 0
    if info.get("rising") and info["trend_years"]:
        reserve = -(-info["trend"] // info["trend_years"])  # деление с округлением вверх
    gap = info["score"] + reserve - total
    need = max(gap, minimum, 0)
    top = DVI_MAX * len(dvi)
    return {
        "place_type": info["place_type"], "label": info["label"], "year": info["year"],
        "score": info["score"], "need": need, "minimum": minimum, "max": top,
        "enough": gap <= minimum, "possible": need <= top, "reserve": reserve,
        "ege_gap": gap,
    }


def dvi_text(dvi, need):
    """Надпись для карточки: «Нужно сдать ДВИ (творческое) минимум на 64 балла — бюджет, проходной 2025»."""
    # «Дополнительное испытание вуза» (код dvi) — это и есть «ДВИ», в скобках не повторяем
    names = ", ".join(d["name"] for d in dvi if d.get("code") != "dvi")
    what = f"ДВИ ({names})" if names else "ДВИ"
    if len(dvi) > 1:
        what += " в сумме"
    where = f"{need['label']}, проходной {need['score']} в {need['year']}"
    if need["reserve"]:
        where += f" + {need['reserve']} запаса: проходной растёт каждый год"
    if not need["possible"]:
        return f"Даже {need['max']} за {what} не хватит до проходного ({where})"
    if need["enough"]:
        if need["minimum"]:
            return f"ЕГЭ уже хватает: {what} достаточно сдать на минимум вуза — {need['minimum']} ({where})"
        return f"ЕГЭ уже хватает: {what} достаточно сдать ({where})"
    n = need["need"]
    return f"Нужно сдать {what} минимум на {n} {plural(n, 'балл', 'балла', 'баллов')} ({where})"


def group_for(diff):
    if diff is None:
        return "unknown"
    if diff >= SAFE_MARGIN:
        return "safe"
    if diff >= REAL_MARGIN:
        return "real"
    if diff >= DREAM_MARGIN:
        return "dream"
    return "low"


def place_info(scores, place_type):
    """Проходной по одному типу мест: последний год с баллом, места и изменение за 2–3 года.

    Возвращает {"place_type", "label", "year", "score", "places", "trend", "trend_years"} или None.
    trend — на сколько изменился проходной (последний год минус самый ранний из трёх последних).
    """
    rows = sorted((s for s in scores if s.place_type == place_type), key=lambda s: s.year)
    if not rows:
        return None
    with_score = [s for s in rows if s.score is not None]
    last = with_score[-1] if with_score else rows[-1]
    info = {
        "place_type": place_type,
        "label": PLACE_LABELS[place_type],
        "year": last.year,
        "score": last.score,
        "places": rows[-1].places,
        "trend": None,
        "trend_years": None,
        "rising": False,  # проходной рос каждый год (из трёх последних лет с баллом)
    }
    recent = with_score[-3:]
    if len(recent) >= 2:
        info["trend"] = recent[-1].score - recent[0].score
        info["trend_years"] = recent[-1].year - recent[0].year
        info["rising"] = all(b.score > a.score for a, b in zip(recent, recent[1:]))
    return info


def plural(n, one, few, many):
    """Слово для числа: plural(1, "год", "года", "лет") → «год», 2 → «года», 5 → «лет»."""
    n = abs(n)
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def _money(value):
    return f"{value:,}".replace(",", " ") + " ₽"


def evaluate(program, exams, all_areas=(), place="any", max_fee=None):
    """Всё о шансах на одну программу. Программа — с prefetch scores и subjects__subject.

    Только шансы и факты о программе. Совпадение с человеком (interest_match, причины
    «Отмечено вами» и т. п., порядок) дописывает apps.recs.scoring по профилю интересов.
    place — "budget", "paid" или "any". При "any" группу определяет бюджет, если у него есть проходной, — всегда, даже
    когда бюджет недостижим (группа low), а платное проходит; шанс на платное тогда — отдельный факт paid_chance
    («платное: надёжно / реально / мечта»). Бюджетных мест нет совсем — группа по платному (only_paid, «только платное»);
    у бюджета нет проходного — тоже по платному. Одно правило для подбора, страницы вуза, «Моего списка» и гайда.
    max_fee — потолок цены в год для платного (None — без ограничения).
    """
    scores = list(program.scores.all())
    exam = exam_total(list(program.subjects.all()), exams)
    area = quiz_services.area_for_direction(program.direction.code, all_areas)

    places = {}
    for kind in ("budget", "paid"):
        info = place_info(scores, kind)
        if info is None:
            continue
        info["diff"] = exam["total"] - info["score"] if exam["status"] == "ok" and info["score"] else None
        info["group"] = group_for(info["diff"])
        places[kind] = info

    # Платное дороже потолка — не рассматриваем
    over_budget = (
        max_fee is not None and program.tuition_fee is not None and program.tuition_fee > max_fee
    )
    allowed = ["budget", "paid"] if place == "any" else [place]
    if over_budget and "paid" in allowed:
        allowed.remove("paid")
    candidates = [places[k] for k in allowed if k in places]

    paid_chance = None  # «Бюджет и платное», строка по бюджету: группа платного (safe / real / dream), иначе None
    if exam["status"] == "unfit":
        group, chosen = "unfit", (candidates[0] if candidates else None)
    else:
        known = [c for c in candidates if c["diff"] is not None]
        if known:
            budget = places.get("budget")
            if place == "any" and budget in known:
                # «Бюджет и платное»: есть бюджетный проходной — группу определяет он, всегда. Платное не подменяет
                # бюджет ни в группе, ни в строке; его шанс — отдельным фактом (paid_chance ниже)
                chosen = budget
            else:
                chosen = min(known, key=lambda c: (GROUP_RANK[c["group"]], c["place_type"] != "budget"))
            group = chosen["group"]
            paid = places.get("paid")
            if chosen is budget and place == "any" and paid in known and paid["group"] in PAID_CHANCE_WORDS:
                paid_chance = paid["group"]
        else:
            chosen, group = (candidates[0] if candidates else None), "unknown"
            if exam["status"] == "ok":
                exam = {**exam, "problem": "Нет проходных баллов прошлых лет — шансы не посчитать",
                        "short": "Нет проходных"}

    # ДВИ: шанс не считаем (результат испытания неизвестен), но говорим, на сколько его сдать.
    # Тип мест — где нужно меньше всего (при равных — бюджет); недостижимые — в конце.
    dvi = None
    if exam["dvi"] and group == "unknown":
        needs = [n for n in (dvi_need(exam["total"], exam["dvi"], c) for c in candidates) if n]
        if needs:
            dvi = min(needs, key=lambda n: (not n["possible"], n["need"], n["ege_gap"], n["place_type"] != "budget"))
            dvi["names"] = [d["name"] for d in exam["dvi"]]
            chosen = places[dvi["place_type"]]
            group = "dvi" if dvi["possible"] else "low"
            if dvi["ege_gap"] <= 0:
                # Одних ЕГЭ уже хватает до проходного: надёжно, запас — без баллов за ДВИ
                group = "safe"
                # (решение — с учётом запаса на рост, а показываем разницу с проходным как у всех)
                chosen = {**chosen, "diff": exam["total"] - chosen["score"], "group": "safe"}
            # Короткой причины нет: в списке вместо неё «С ДВИ · от N» или «Не хватит даже с ДВИ» (item["dvi"])
            exam = {**exam, "problem": dvi_text(exam["dvi"], dvi), "short": None}
        else:
            exam = {**exam, "short": "Нет проходных"}  # ДВИ есть, а считать не от чего

    item = {
        "program": program,
        "university": program.university,
        "direction": program.direction,
        "area": {"code": area.code, "name": area.name} if area else None,
        "type_code": area.type_code if area else None,  # цвет (класс c--<код>)
        "interest_match": False,  # recs.scoring: match не меньше порога из weights.py
        "marked": False,  # recs.scoring.annotate: область программы отмечена («Мои области»); нужен шаблонам всегда
        "total": exam["total"],
        "used": exam["used"],
        # Из чего сложилась сумма (только показ, расчёт тот же): предметы, вошедшие в total
        # (обязательные + лучший из «или»-группы), названия строчными, и достижения.
        # Пусто, если сумма не посчитана (нет баллов, предметов или не хватает ЕГЭ).
        "exam_parts": [{"name": u["name"].lower(), "score": u["score"]} for u in exam["used"]],
        "bonus": exams.get("bonus", 0) if exam["total"] is not None else 0,
        "problem": exam["problem"],
        # Причина одной короткой строкой («Нужен ЕГЭ: Физика», «Нет проходных») для списков; None — причины нет
        "short": exam["short"],
        "dvi": dvi,  # None или dvi_need() + names — сколько нужно за ДВИ (шаблон: item.dvi.need)
        "group": group,
        "place": chosen,               # по какому типу мест считали группу
        "paid_chance": paid_chance,    # «платное: надёжно» в строке (при «Бюджет и платное» и строке по бюджету)
        "paid_chance_word": PAID_CHANCE_WORDS.get(paid_chance),
        "only_paid": "budget" not in places and bool(chosen) and chosen["place_type"] == "paid",  # «только платное»
        "budget": places.get("budget"),
        "paid": places.get("paid"),
        "diff": chosen["diff"] if chosen else None,
        "fee": program.tuition_fee,
        "over_budget": over_budget,
        # Не показываем: есть данные о местах, но нужного типа нет, или платное дороже потолка.
        # Если данных о местах нет совсем — оставляем (группа unknown): мы просто не знаем.
        "excluded": (bool(places) and not candidates) or (place == "paid" and over_budget),
        "chart": score_chart(scores, size=MINI),
    }
    item["reasons"], item["notes"] = _reasons(item)
    return item


def _reasons(item):
    """Короткие строки для карточки (без причин из профиля — их ставит recs.scoring первыми).

    Возвращает (reasons, notes):
      reasons — всё подряд: сравнение с проходным, тренд, problem, город, места, цена;
      notes   — только то, чего нет в остальных полях карточки: тренд, места, цена
                (без сравнения с проходным, item.problem и города — их карточка показывает отдельно).
    """
    chosen = item["place"]
    compare = trend = places = fee = None
    if chosen and item["diff"] is not None:
        sign = "+" if item["diff"] > 0 else ""
        compare = (
            f"{item['total']} против проходного {chosen['score']} в {chosen['year']} "
            f"({chosen['label']}, {sign}{item['diff']})"
        )
    if chosen and chosen["trend"]:
        years = chosen["trend_years"]
        verb = "вырос" if chosen["trend"] > 0 else "снизился"
        trend = f"Проходной {verb} на {abs(chosen['trend'])} за {years} {plural(years, 'год', 'года', 'лет')}"
    budget = item["budget"]
    if budget and budget["places"]:
        places = f"Бюджетных мест: {budget['places']}"
    if item["fee"] and (not chosen or chosen["place_type"] == "paid" or not budget):
        fee = f"Платное: {_money(item['fee'])} в год"

    reasons = [compare, trend, item["problem"], item["university"].city, places, fee]
    notes = [trend, places, fee]
    return [r for r in reasons if r], [n for n in notes if n]


# ---------- Подбор целиком ----------

def programs_queryset():
    return (
        Program.objects
        .select_related("university", "direction", "faculty")
        .prefetch_related("scores", "subjects__subject")
    )


def area_options():
    """Области для фильтра: [{"code", "name", "type_code", "programs_count"}, …] — только те,
    где есть программы, больше программ — выше. type_code — цвет чипа (класс c--<код>)."""
    codes = list(Program.objects.values_list("direction__code", flat=True))
    return quiz_services.top_areas(codes, quiz_services.all_areas(), n=None)


def area_choices(options=None):
    """То же для choices формы: [(code, name), …]."""
    return [(a["code"], a["name"]) for a in (options if options is not None else area_options())]


def program_cities():
    """Города, где есть хотя бы одна программа, по алфавиту — для фильтра города в подборе и в вузах.
    Город, где вузы есть, а программ нет, в списке не нужен: выбор дал бы ноль программ."""
    from apps.catalog.models import University

    return list(University.objects.filter(programs__isnull=False).order_by("city").values_list("city", flat=True).distinct())


def university_options():
    """Вузы для окна выбора: [{"slug", "name", "short_name", "city", "search"}, …] по алфавиту.

    search — строка для поиска в браузере: и короткое название, и обычное, и город, в нижнем регистре.
    Только вузы, у которых есть программы."""
    from apps.catalog.models import University

    unis = University.objects.filter(programs__isnull=False).distinct().order_by("name")
    return [
        {
            "slug": u.slug, "name": u.name, "short_name": u.short_name, "city": u.city,
            "search": " ".join(filter(None, (u.short_name, u.name, u.city))).lower(),
        }
        for u in unis
    ]


def podbor(profile, area_codes=(), city="", place="any", max_fee=None, only_areas=False, unknown_limit=30,
           uni_slugs=()):
    """Подбор программ.

    profile — профиль интересов (apps.recs.profile): баллы и порядок внутри групп по нему.
    area_codes — отмеченные чипы; с only_areas — показывать только программы этих областей.
    uni_slugs — выбранные вузы (slug); пусто — программы всех вузов.
    Возвращает словарь:
      groups   — [{"code", "title", "hint", "items": [...]}, …] — надёжно / реально / мечта
      unknown  — программы без оценки шансов (до unknown_limit штук), подходящие по фильтрам
      unknown_count — сколько их всего
      unfit    — [{"item"…}] не подходят по предметам (до 10, для блока «Почему нет X»)
      unfit_count, low_count — сколько не подошло по предметам и сколько «не хватает много»
      paid_only_count — из low: бюджет недостижим, а платное проходит (только при place="any")
      total    — сколько программ прошло фильтры города, цены и областей
      shown    — сколько из них во вкладках подбора: группы и «Без оценки» (без «не хватает много» и «не подходят
                 предметы») — это число пишет «Найдено N»
      has_exams — введены ли баллы
    """
    from apps.recs.scoring import diversify, rank_items  # здесь: recs сам импортирует этот модуль

    exams = profile.exams
    all_areas = profile.all_areas
    wanted = [a for a in all_areas if a.code in set(area_codes)]

    programs = programs_queryset()
    if city:
        programs = programs.filter(university__city=city)
    if uni_slugs:
        programs = programs.filter(university__slug__in=uni_slugs)

    items = []
    for program in programs:
        if only_areas and wanted and not any(a.matches_code(program.direction.code) for a in wanted):
            continue
        item = evaluate(program, exams, all_areas, place, max_fee)
        if item["excluded"]:
            continue
        items.append(item)

    # Порядок внутри групп — по счёту из профиля (план, 4.6): интересы, досягаемость, сила программы;
    # один вуз не занимает подряд весь список (план, 4.6)
    items = diversify(rank_items(items, profile))
    groups = []
    for code, title, hint in GROUPS:
        group_items = [i for i in items if i["group"] == code]
        groups.append({"code": code, "title": title, "hint": hint, "items": group_items})

    unknown = [i for i in items if i["group"] == "unknown"]
    unfit = [i for i in items if i["group"] == "unfit"]
    return {
        "groups": groups,
        "unknown": unknown[:unknown_limit],
        "unknown_count": len(unknown),
        "unfit": unfit[:10],
        "unfit_count": len(unfit),
        "low_count": sum(1 for i in items if i["group"] == "low"),
        # «Бюджет и платное»: бюджет недостижим (ниже «Мечты»), а платное проходит — в группы не попадают, их число
        # пишет тихая строка под вкладками «Ещё N программ доступны только на платной основе»
        "paid_only_count": sum(1 for i in items if i["group"] == "low" and i["paid_chance"]),
        "total": len(items),
        "shown": sum(len(g["items"]) for g in groups) + len(unknown),
        "has_exams": bool(exams["scores"]),
    }


# ---------- «Мой список» ----------

def saved_items(user, profile):
    """Программы из «Моего списка» с шансами (тип мест — где шансы лучше), свежие сверху.

    Совпадение с человеком и причины — из профиля (apps.recs.scoring).
    """
    from apps.recs.scoring import annotate  # здесь: recs сам импортирует этот модуль

    programs = programs_queryset().filter(saved_by__user=user).order_by("-saved_by__created_at")
    return [annotate(evaluate(p, profile.exams, profile.all_areas), profile) for p in programs]


def list_summary(items):
    """Сводка по «Моему списку»: сколько в каждой группе и подсказки по балансу.

    Возвращает {"counts": {"safe": 1, …}, "universities": 3, "hints": ["…", …]}.
    """
    counts = {code: 0 for code in ("safe", "real", "dream", "dvi", "low", "unknown", "unfit")}
    for i in items:
        counts[i["group"]] += 1
    universities = len({i["university"].id for i in items})

    hints = []
    if items:
        if counts["unfit"]:
            hints.append("В списке есть программы, куда не подходят ваши предметы ЕГЭ.")
        if not counts["safe"] and (counts["real"] or counts["dream"] or counts["low"]):
            hints.append("Нет программ в группе «Надёжно». Добавьте вариант с запасом баллов относительно проходного прошлого года.")
        if counts["safe"] and not (counts["real"] or counts["dream"]) and len(items) >= 2:
            hints.append("Можно добавить программы из групп «Реально» и «Мечта».")
        if universities > MAX_UNIVERSITIES:
            hints.append(
                f"В списке {universities} вузов, а подать документы можно не больше чем в {MAX_UNIVERSITIES}."
            )
    return {"counts": counts, "universities": universities, "hints": hints}
