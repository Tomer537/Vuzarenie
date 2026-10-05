"""Профиль интересов: все сигналы о человеке в одном месте (план, разделы 2, 4.1–4.2, 10.3).

  load_context(user, quiz_result, exams) — достаёт из базы то, что нужно профилю (несколько запросов);
  build_profile(store, context)          — считает профиль, без request;
  get_profile(request)                   — обёртка для view: собирает один раз за запрос.
"""
from dataclasses import dataclass, field

from apps.catalog.models import Program
from apps.podbor import services as podbor_services
from apps.quiz import services as quiz_services
from apps.quiz.models import InterestType

from . import weights
from .interests import MANUAL, OFF, ON, QUIZ, strong_types
from .store import UserStore, get_store


@dataclass
class UserContext:
    """Сырые данные о человеке. Для гостя saved и liked пустые."""

    quiz_result: object = None  # QuizResult версии 2 (из базы или сессии гостя) или None

    @property
    def type_scores(self):
        """Проценты типов последнего теста {"artistic": 71, …} или None."""
        return self.quiz_result.scores if self.quiz_result else None
    exams: dict = field(default_factory=podbor_services.empty_exams)
    # «Мой список»: [{"program_id", "direction_id", "direction_code", "university_id", "university_name"}, …]
    saved: list = field(default_factory=list)
    liked: dict = field(default_factory=dict)  # {id лайкнутого вуза: [коды направлений его программ]}
    areas: list = field(default_factory=list)  # все InterestArea с main_type
    type_names: dict = field(default_factory=dict)  # {"artistic": "Творец", …}


@dataclass
class AreaState:
    """Одна область в профиле."""

    code: str
    name: str
    type_code: str | None
    weight: float = 0.0
    state: str | None = None    # on / off / None — нет записи
    source: str | None = None   # quiz / manual / None
    excluded: bool = False      # off / manual: человек сам сказал «не моё»
    saved_count: int = 0        # сколько программ этой области в «Моём списке»
    reasons: list = field(default_factory=list)  # для человека: «Отмечено вами», «По тесту: творец»
    contributions: list = field(default_factory=list)  # для recs_explain: [("сохранено: 2", 0.3), …]


@dataclass
class InterestProfile:
    areas: dict            # {код области: AreaState}, в порядке областей в базе
    interests_on: list     # коды «on» — отмеченные чипы
    excluded: set          # коды исключённых областей
    type_scores: dict | None  # проценты последнего теста или None — страницам, чтобы не читать тест ещё раз
    quiz_result: object       # последний результат теста (версия 2) или None
    lead_types: list  # ведущие типы — все типы с отмеченными областями, в порядке полос (lead_types_of)
    lead_areas: list  # все «Мои интересы» (коды on) — только их метки областей цветные, без ограничения по типам
    strong_types: list
    saved_program_ids: set
    saved_direction_ids: set
    saved_by_direction: dict  # {id направления: [(id вуза, название вуза), …]} — для «того же направления»
    liked_university_ids: set
    prefs: dict            # {"city", "place", "max_fee"}
    exams: dict
    has_exams: bool
    has_interest_signals: bool  # интересы, тест, список или лайки — для перспективного (план, 6.3)
    # Режим «все области» (prefs["all_areas"]): веса всех областей 0, причин про области и тест нет,
    # ведущих типов нет; остаются только бонусы программы — направление, лайк вуза, город
    all_areas_mode: bool
    has_signals: bool           # то же или баллы ЕГЭ — для порядка вузов (план, 4.6)
    all_areas: list = field(default_factory=list, repr=False)
    _area_by_code: dict = field(default_factory=dict, repr=False)

    def area_for(self, direction_code):
        """AreaState области направления или None. Запоминает ответ: направлений меньше, чем программ."""
        if direction_code not in self._area_by_code:
            area = quiz_services.area_for_direction(direction_code, self.all_areas)
            self._area_by_code[direction_code] = self.areas.get(area.code) if area else None
        return self._area_by_code[direction_code]


def _combine(contributions):
    """Вес = 1 − Π(1 − вклад): сигналы усиливают друг друга, но вес не больше 1 (план, 4)."""
    rest = 1.0
    for _, value in contributions:
        rest *= 1 - value
    return 1 - rest


def lead_types_of(areas, interests_on, type_scores, type_order):
    """Ведущие типы: все типы, у которых отмечена хотя бы одна область («Мои интересы», on).

    Без ограничения по количеству. Порядок — как у полос: по проценту теста (type_scores), а без
    теста — по весу типа (наибольший вес его областей среди «Моих интересов»); при равенстве —
    фиксированный порядок типов на сайте (type_order, InterestType.order). Код типа не решает.
    """
    type_weight = {}
    for code in interests_on:
        area = areas[code]
        if area.type_code:
            type_weight[area.type_code] = max(type_weight.get(area.type_code, 0.0), area.weight)

    def position(t):
        return type_order.index(t) if t in type_order else len(type_order)

    if type_scores:
        return sorted(type_weight, key=lambda t: (-type_scores.get(t, 0), position(t)))
    return sorted(type_weight, key=lambda t: (-type_weight[t], position(t)))


def build_profile(store, context):
    """Профиль из хранилища интересов и данных о человеке. Без request и без записи в базу."""
    prefs = store.get_prefs()
    all_areas_mode = prefs["all_areas"]
    # В режиме «все области» интересов нет (сняты), а тест, список и лайки областям вес не дают
    interests = {} if all_areas_mode else store.get_all()
    strong = strong_types(context.quiz_result)  # для recs_explain; на вес областей тест влияет только чипами

    saved_by_area = {}
    for row in context.saved:
        area = quiz_services.area_for_direction(row["direction_code"], context.areas)
        if area:
            saved_by_area[area.code] = saved_by_area.get(area.code, 0) + 1

    liked_by_area = {}
    for codes in context.liked.values():
        for area in context.areas:
            if any(area.matches_code(code) for code in codes):
                liked_by_area[area.code] = liked_by_area.get(area.code, 0) + 1

    areas = {}
    for area in context.areas:
        state = AreaState(
            code=area.code, name=area.name, type_code=area.type_code,
            saved_count=saved_by_area.get(area.code, 0),
        )
        record = interests.get(area.code)
        if record:
            state.state, state.source = record["state"], record["source"]

        if state.state == OFF:
            state.excluded = True
            state.reasons.append("Вы исключили эту область")
            state.contributions.append(("исключена вами", 0.0))
            areas[area.code] = state
            continue

        type_name = context.type_names.get(area.type_code, "").lower()
        if state.state == ON and state.source == MANUAL:
            state.reasons.append("Отмечено вами")
            state.contributions.append(("отмечено вами", weights.CONTRIB_MANUAL_ON))
        elif state.state == ON and state.source == QUIZ:
            state.reasons.append(f"По тесту: {type_name}")
            state.contributions.append(("по тесту", weights.CONTRIB_QUIZ_ON))

        if not all_areas_mode:
            for _ in range(saved_by_area.get(area.code, 0)):
                state.contributions.append(("программа в списке", weights.CONTRIB_SAVED_PROGRAM))
            for _ in range(min(liked_by_area.get(area.code, 0), weights.MAX_LIKED_UNIVERSITIES)):
                state.contributions.append(("лайкнутый вуз", weights.CONTRIB_LIKED_UNIVERSITY))

        state.weight = _combine(state.contributions)
        areas[area.code] = state

    saved_by_direction = {}
    for row in context.saved:
        saved_by_direction.setdefault(row["direction_id"], []).append((row["university_id"], row["university_name"]))

    interests_on = [code for code, a in areas.items() if a.state == ON]
    lead_types = lead_types_of(areas, interests_on, context.type_scores, list(context.type_names))
    has_exams = bool(context.exams["scores"])
    has_interest_signals = bool(interests or context.quiz_result or context.saved or context.liked)
    return InterestProfile(
        areas=areas,
        interests_on=interests_on,
        excluded={code for code, a in areas.items() if a.excluded},
        type_scores=context.type_scores,
        quiz_result=context.quiz_result,
        lead_types=lead_types,
        # Метка области цветная, только если отмечена сама область — любая, не только ведущих типов:
        # неотмеченная область того же типа (Экономика при отмеченной Математике) остаётся серой
        lead_areas=list(interests_on),
        strong_types=strong,
        saved_program_ids={row["program_id"] for row in context.saved},
        saved_direction_ids=set(saved_by_direction),
        saved_by_direction=saved_by_direction,
        liked_university_ids=set(context.liked),
        prefs=prefs,
        exams=context.exams,
        has_exams=has_exams,
        has_interest_signals=has_interest_signals,
        has_signals=has_interest_signals or has_exams,
        all_areas_mode=all_areas_mode,
        all_areas=context.areas,
    )


def load_context(user, quiz_result, exams):
    """Данные для профиля из базы. user=None — гость: без списка и лайков."""
    context = UserContext(
        quiz_result=quiz_result,
        exams=exams,
        areas=quiz_services.all_areas(),
        type_names=dict(InterestType.objects.values_list("code", "name")),
    )
    if user is None:
        return context

    saved = user.saved_programs.select_related("program__direction", "program__university")
    context.saved = [
        {
            "program_id": s.program_id,
            "direction_id": s.program.direction_id,
            "direction_code": s.program.direction.code,
            "university_id": s.program.university_id,
            "university_name": s.program.university.short_name or s.program.university.name,
        }
        for s in saved
    ]
    liked_ids = list(user.favorites.values_list("university_id", flat=True))
    context.liked = {uid: [] for uid in liked_ids}
    for uid, code in Program.objects.filter(university_id__in=liked_ids).values_list("university_id", "direction__code"):
        context.liked[uid].append(code)
    return context


def profile_for_user(user):
    """Профиль пользователя без request (recs_explain, recs_personas)."""
    context = load_context(user, quiz_services.latest_result(user), podbor_services.user_exams(user))
    return build_profile(UserStore(user), context)


def get_profile(request):
    """Профиль текущего человека. Собирается один раз за запрос и запоминается в request."""
    profile = getattr(request, "_recs_profile", None)
    if profile is None:
        user = request.user if request.user.is_authenticated else None
        context = load_context(user, quiz_services.current_result(request), podbor_services.get_exams(request))
        profile = build_profile(get_store(request), context)
        request._recs_profile = profile
    return profile
