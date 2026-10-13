import random
from urllib.parse import urlencode

from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from apps.comments.forms import CommentForm
from apps.comments.models import Comment
from apps.news import services as news_services
from apps.quiz import figures as quiz_figures
from apps.quiz import services as quiz_services
from apps.quiz.models import InterestType
from apps.podbor import services as podbor_services
from apps.quiz import config as quiz_config
from apps.recs import scoring as recs_scoring
from apps.recs.profile import get_profile
from apps.recs import weights
from apps.recs.weights import SUITABLE_GROUPS
from apps.scores.models import Subject
from apps.scores.services import score_chart

from .models import Program, University


def _liked_ids(request):
    """id вузов, которые лайкнул текущий пользователь (для гостя пусто)."""
    if request.user.is_authenticated:
        return set(request.user.favorites.values_list("university_id", flat=True))
    return set()


def _with_counts(queryset):
    # distinct=True: без него два Count в одном запросе перемножают друг друга
    return queryset.annotate(
        programs_count=Count("programs", distinct=True),
        likes_count=Count("favorites", distinct=True),
        comments_count=Count("comments", filter=Q(comments__status="published"), distinct=True),
    )


def _comments_for(university):
    """Комментарии верхнего уровня (новые сверху) с ответами (старые сверху).

    Удалённые автором показываем, только если на них есть видимые ответы.
    """
    replies = Comment.objects.filter(status="published").select_related("user").order_by("created_at")
    comments = (
        university.comments
        .filter(parent=None, status__in=["published", "deleted"])
        .select_related("user")
        .prefetch_related(Prefetch("replies", queryset=replies, to_attr="visible_replies"))
    )
    return [c for c in comments if c.status == "published" or c.visible_replies]


# Группы шансов, которые считаем «подходит»: те же, что «подходящая программа» в профиле (надёжно, реально,
# с ДВИ, мечта). Берём прямо из weights, чтобы определения в профиле и на странице вуза не расходились
FIT_GROUPS = SUITABLE_GROUPS
FACULTY_TYPES = 4
AREA_ROWS = 3  # строк в плитке «Области» страницы вуза
# Начала полных причин, которые в подробностях ничего не добавляют к короткой подписи строки
NOTHING_TO_SAY = ("Нет проходных баллов", "Вуз ещё не указал предметы")


def has_interest_weights(profile):
    """Есть ли у человека интересы, по которым программа может стать «подходящей» (область с весом не меньше
    порога профиля — отмеченная вручную или по тесту): тогда «подходит» решают и они. Одна сохранённая программа
    (вес 0.3) или лайк вуза — слишком слабый сигнал, область по ним не отбирает."""
    return any(area.weight >= weights.MATCH_THRESHOLD for area in profile.areas.values())


def is_fit(item, profile):
    """«Подходит ли программа этому человеку» — единое определение для счётчиков в папках («9 из 13 подходят»)
    и фраз над списком программ.

    Есть интересы — ровно как в профиле (recs.scoring.is_suitable): совпадение с интересами не меньше порога,
    а с баллами ещё и группа шанса не хуже «Мечты» (надёжно / реально / с ДВИ / мечта).
    Интересов нет — с баллами только группа шанса, без баллов только совпадение (бонусы города, списка).
    Программа исключённой области (счёт 0) не подходит никогда.
    """
    if item["score"] <= 0:
        return False
    if has_interest_weights(profile):
        return recs_scoring.is_suitable(item, profile)
    if profile.has_exams:
        return item["group"] in FIT_GROUPS
    return item["interest_match"]


def _types_of(programs):
    """Точки в заголовке факультета: типы интересов программ группы, самые частые первыми, не больше четырёх.
    Две области одного типа — одна точка (цвет у них всё равно один). На странице вуза все точки цветные.
    [{"type_code", "names"}]: names — области этого типа через запятую для подсказки, частые первыми.
    Программы без области не считаются."""
    by_type, by_area = {}, {}
    for program in programs:
        area, type_code = program.item["area"], program.item["type_code"]
        if area is None or type_code is None:
            continue
        by_type[type_code] = by_type.get(type_code, 0) + 1
        counts = by_area.setdefault(type_code, {})
        counts[area["name"]] = counts.get(area["name"], 0) + 1
    order = sorted(by_type, key=lambda code: -by_type[code])  # sorted устойчивый: при равенстве — как в списке
    return [
        {"type_code": code, "names": ", ".join(sorted(by_area[code], key=lambda name: -by_area[code][name]))}
        for code in order[:FACULTY_TYPES]
    ]


def group_by_faculty(programs, profile):
    """Программы по факультетам: факультеты по порядку (position, сокращение), внутри — как пришли
    (по счёту профиля). Программы без факультета — последней группой с faculty=None.
    Ни у одной программы нет факультета → None: шаблон покажет плоский список.

    У каждой программы должен быть .item (evaluate_programs). К группе дописываются:
      count      — число программ;
      type_codes — типы интересов программ для точек в заголовке (_types_of);
      fit_count  — сколько программ подходит этому человеку (is_fit).
    Папки всегда закрыты: открывает их только клик или якорь #program-<id> (tabs.js).
    """
    if not any(p.faculty_id for p in programs):
        return None
    groups = {}
    for program in programs:
        groups.setdefault(program.faculty, []).append(program)
    order = sorted(
        (f for f in groups if f is not None),
        key=lambda f: (f.position, f.short_name or f.name, f.name),
    )
    if None in groups:
        order.append(None)
    return [
        {
            "faculty": f,
            "programs": groups[f],
            "count": len(groups[f]),
            "type_codes": _types_of(groups[f]),
            "fit_count": sum(is_fit(p.item, profile) for p in groups[f]),
        }
        for f in order
    ]


def _prepare_row(program, has_scores, scores_year):
    """Что строке программы нужно сверх item и chart. Всё из уже загруженного (prefetch), без запросов.

      score      — число справа: с баллами проходной того типа мест, по которому посчитан шанс (item["place"]),
                   без них — последний год (бюджет важнее платного) из chart; None — проходных нет;
      score_kind, score_year — отклонения от «бюджет, {scores_year}» для подписи рядом с шансом: «платное», год (иначе None);
      form_note  — форма обучения строчными, только если не очная (иначе None);
      you        — «Ваша сумма ЕГЭ» в парах подробностей: сумма баллов человека (только с баллами);
      places     — {"year", "places"} бюджетные места последнего года, где они известны, или None;
      show_exams — в подробностях «Что сдавать»: с баллами предметы уходят из строки в подробности, без баллов
                   там только предметы с минимальными баллами (в строке они уже написаны);
      show_problem — полный текст причины (item["problem"]), если в строке её короткая версия или вывод про ДВИ;
      has_details — есть что раскрыть кроме направления и повторов короткой причины: нет — строка без стрелки.
    """
    item, chart = program.item, program.chart
    info = item["place"] if has_scores and item["place"] and item["place"]["score"] else chart["latest"]
    program.score = info
    # Отклонения от «бюджет, {scores_year}»: тип мест (если не бюджет) и год (если не последний)
    program.score_kind = info["label"] if info and info["place_type"] != "budget" else None
    program.score_year = info["year"] if info and info["year"] != scores_year else None
    program.form_note = (
        program.get_study_form_display().lower() if program.study_form != Program.StudyForm.FULL_TIME else None
    )
    program.you = item["total"] if has_scores and item["total"] is not None else None
    program.places = next(
        ({"year": row["year"], "places": row["places"]} for row in chart["table"] if row["places"]), None,
    )
    subjects = program.subjects.all()
    program.has_min_scores = any(ps.min_score for ps in subjects)
    # Полный текст причины — только если он говорит больше короткой подписи; «нет проходных» и «предметы не указаны»
    # строка уже сказала сама
    program.show_problem = bool(
        has_scores and item["problem"] and item["problem"] != item["short"]
        and not item["problem"].startswith(NOTHING_TO_SAY)
    )
    program.show_exams = bool((has_scores or program.has_min_scores) and subjects) or program.show_problem
    program.has_left = bool(chart["has_chart"] or program.places)
    # Раскрываем, только если есть что-то кроме направления, повтора короткой причины и «нет проходных / предметы не указаны»
    program.has_details = bool(
        program.has_left or program.show_exams or chart["latest"] or program.description
        or program.duration_years or program.tuition_fee or program.you is not None
    )


def university_detail(request, slug):
    university = get_object_or_404(_with_counts(University.objects.all()), slug=slug)
    profile = get_profile(request)
    # Программы вуза по счёту из профиля: интересы, список, лайк, шанс (план, 4.5)
    items = recs_scoring.evaluate_programs(
        profile, podbor_services.programs_queryset().filter(university=university),
    )
    has_scores = profile.has_exams  # баллы ЕГЭ введены (как в подборе): строка показывает шанс, а не предметы
    programs = []
    for item in items:
        program = item["program"]
        # Шанс, проходной по выбранному типу мест, problem, short, dvi — для строки программы (как в карточке подбора)
        program.item = item
        # Полный график (с числами у точек) — в подробностях строки программы (визуальный план v3, 10 и 12.11)
        program.chart = score_chart(program.scores.all())
        program.type_code = item["type_code"]  # цветная точка в списке программ
        programs.append(program)

    # Последний год с проходными у программ вуза: в строке пишем только отклонения от «бюджет, этот год»
    years = [p.chart["latest"]["year"] for p in programs if p.chart["latest"]]
    scores_year = max(years) if years else None
    for program in programs:
        _prepare_row(program, has_scores, scores_year)

    featured = recs_scoring.featured(items, profile)
    # Области выбраны, а программ нужных областей в вузе нет: над списком одна фраза
    interests_empty = has_interest_weights(profile) and not any(i["interest_match"] and i["score"] > 0 for i in items)
    codes = [p.direction.code for p in programs]
    # Плитка «Области»: отмеченные первыми, потом по числу программ; на этой странице все цветные (type_class)
    every_area = quiz_services.top_areas(codes, profile.all_areas, n=None, marked=profile.interests_on)
    university_areas = every_area[:AREA_ROWS]
    # Фигуры фона — как раньше, по двум областям с наибольшим числом программ (без учёта выбранных): срез того же списка
    by_count = sorted(every_area, key=lambda a: (-a["programs_count"], a["name"]))
    figure_areas = [a["code"] for a in by_count[:2]]
    return render(request, "catalog/university_detail.html", {
        "university": university,
        "programs": programs,
        # Вкладка «Программы»: у вуза есть факультеты — раскрывающиеся папки, нет — плоский список.
        # [{"faculty": Faculty или None («Другие программы»), "programs", "count", "type_codes", "fit_count"}];
        # None — ни одна программа не привязана к факультету
        "program_groups": group_by_faculty(programs, profile),
        "has_scores": has_scores,
        "scores_year": scores_year,  # «Проходной — бюджет, 2025, если не указано другое»; None — проходных нет
        # Есть хоть одна подходящая программа (is_fit): нет таких и баллы введены — фраза «здесь нет программ, куда вы проходите»
        "any_fit": any(is_fit(i, profile) for i in items),
        "interests_empty": interests_empty,  # «По вашим интересам здесь пока ничего нет»
        "saved_ids": profile.saved_program_ids,  # «В мой список» / «В списке» (для гостя пусто)
        "university_areas": university_areas,  # до AREA_ROWS строк [{"code", "name", "type_code", "programs_count", "marked"}]
        "university_areas_more": max(len(every_area) - AREA_ROWS, 0),  # «ещё N»
        "figure_areas": figure_areas,
        "liked_ids": profile.liked_university_ids,
        "comments": _comments_for(university),
        "comment_form": CommentForm(),
        # Крупное число с мини-графиком в шапке вуза (визуальный план v3, 13):
        # программа вуза с лучшим счётом среди тех, у кого есть проходные (карта кода, Р7)
        "featured": featured,  # цвет плитки — featured.type_code (на странице вуза все цветные)
        # Вкладка «Новости»: опубликованные новости вуза, новые сверху. 49 = 7 блоков по 7:
        # видны первые 7, остальные открывает «Показать ещё» (components/_news_grid.html)
        # [NewsItem(id, title, url, published_at, summary)]
        "news": news_services.for_university(university, limit=49),
        # Плитка-галерея справа от карты: [UniversityPhoto]; адрес картинки — photo.src
        # (свой файл или ссылка на Яндекс).
        # Пусто — фото ещё не собраны (python manage.py fetch_photos), плитку не показываем.
        # Битые (is_broken, ставят fetch_photos / check_photos) не отдаём: «Фото N» сразу точное
        "photos": university.photos.filter(is_visible=True, is_broken=False),
    })


def _showcase(profile):
    """Вузы для ленты и главной и витрина: вуз с лучшей программой (recs.scoring.featured) первым, остальные по счёту
    вуза (план, 4.6). Та же функция featured выбирает плитку «Проходной» на странице вуза. [(вузы, витрина или None)]"""
    items = recs_scoring.evaluate_programs(profile)  # все программы со счётом по профилю
    return recs_scoring.showcase(list(_with_counts(University.objects.all())), items, profile)


def feed(request):
    profile = get_profile(request)
    universities, featured = _showcase(profile)

    scores = profile.type_scores  # последний результат теста или None
    context = {
        "liked_ids": profile.liked_university_ids,
        "personalized": bool(scores),  # тест пройден: карточка «Ваши типы интересов» с полосами
        "has_signals": profile.has_signals,  # есть интересы, тест, список, лайки или баллы: своя подпись
        # метки областей в карточках
        "universities": quiz_services.attach_areas(universities, areas=profile.all_areas, marked=profile.interests_on),
        # Первая карточка выделена: программа с лучшим счётом среди тех, у кого есть проходные
        "featured": featured,
        "figure_areas": recs_scoring.figure_areas(profile),
        "lead_types": profile.lead_types,  # главные полосы «Ваши типы интересов»: все типы с выбранными областями; остальные приглушены
    }
    if scores:
        types = quiz_services.ranked_types(scores)  # все шесть с .score для полос «Ваши типы интересов»
        context["types"] = types
        # Заголовок карточки: все главные типы в порядке полос («Практик, исследователь и творец»)
        context["lead_title"] = recs_scoring.lead_title(profile.lead_types, {t.code: t.name for t in types})
    return render(request, "catalog/feed.html", context)


def _type_tiles(areas, types, lead_types):
    """«Компас интересов»: шесть типов с областями, числом программ и ссылкой в подбор.

    areas — top_areas (только области с программами); у типа без таких областей плитки нет.
    Фигура плитки — первая фигура первой области типа (apps.quiz.figures)."""
    by_type = {}
    for a in areas:
        by_type.setdefault(a["type_code"], []).append(a)
    tiles = []
    for t in types:
        mine = by_type.get(t.code)
        if not mine:
            continue
        svg = next((f["svg"] for a in mine for f in quiz_figures.area_figures(a["code"])[:1]), "")
        tiles.append({
            "code": t.code,
            "name": t.name,
            "areas": mine,
            "programs_count": sum(a["programs_count"] for a in mine),
            "marked": t.code in lead_types,
            "svg": svg,
            "url": f"{reverse('podbor')}?{urlencode([('areas', a['code']) for a in mine] + [('only_areas', 'on')])}",
        })
    return tiles


def _subject_columns(n=3):
    """Предметы ЕГЭ короткими названиями («Математика (профильная)» → «Математика»), разложенные по n колонкам."""
    names = [name.split(" (")[0] for name in Subject.objects.filter(is_ege=True).values_list("name", flat=True)]
    return [names[i::n] for i in range(n)]


def _result_summary(items):
    """Итог для инструкции тем, кто ввёл баллы: сколько программ надёжно / реально / мечта и три лучших варианта
    (из разных вузов). items — evaluate_programs, уже по счёту."""
    counts = {code: 0 for code in ("safe", "real", "dream")}
    top, used = [], set()
    for item in items:
        if item["group"] in counts:
            counts[item["group"]] += 1
            if len(top) < 3 and item["university"].id not in used:
                top.append(item)
                used.add(item["university"].id)
    counts["total"] = sum(counts.values())
    return {"counts": counts, "top": top}


GUIDE_UNIVERSITIES = 3  # карточек в главе «Вузы»
GUIDE_POOL = 12  # из скольких лучших по профилю вузов выбираем случайные


def _guide_universities(profile):
    """Вузы для главы «Вузы» в инструкции: каждый раз случайные, чтобы не показывать одни и те же.
    Есть тест или баллы — выбираем из GUIDE_POOL лучших по профилю, иначе из всех вузов с программами."""
    universities = list(_with_counts(University.objects.all()).filter(programs_count__gt=0))
    if profile.type_scores or profile.has_exams:
        items = recs_scoring.evaluate_programs(profile)
        universities = recs_scoring.rank_universities(universities, items, profile)[:GUIDE_POOL]
    return random.sample(universities, min(GUIDE_UNIVERSITIES, len(universities)))


def home(request):
    """Стартовая страница: действия сервиса и сохранённые данные текущего человека."""
    profile = get_profile(request)
    return render(request, "home.html", {
        "returning": profile.has_signals,
        "has_exams": profile.has_exams,
        "has_quiz": bool(profile.type_scores),
        "exams": podbor_services.exams_list(profile.exams) if profile.has_exams else [],
        "bonus": profile.exams.get("bonus", 0),
        "saved_count": len(profile.saved_program_ids),
        "liked_count": len(profile.liked_university_ids),
        "stats": {"programs": Program.objects.count(), "universities": University.objects.count()},
    })


def guide(request):
    profile = get_profile(request)
    direction_codes = list(Program.objects.values_list("direction__code", flat=True))
    areas = quiz_services.top_areas(direction_codes, profile.all_areas, n=None, marked=profile.interests_on)
    types = list(InterestType.objects.all())

    summary = None
    if profile.has_exams:
        summary = _result_summary(recs_scoring.evaluate_programs(profile))
    samples = _guide_universities(profile)

    return render(request, "guide.html", {
        "summary": summary,  # None, пока баллы не введены
        "subject_cols": _subject_columns(),  # глава «Баллы»: три колонки названий для вращающихся лент
        "groups": [g for g in podbor_services.GROUPS if g[0] != "dvi"],  # глава «Подбор» для гостя: (код, название, подсказка)
        "samples": samples,
        "type_tiles": _type_tiles(areas, types, profile.lead_types),
        "news": news_services.latest_mixed(),
        "stats": {
            "programs": len(direction_codes),
            "universities": University.objects.count(),
            "areas": len(areas),
        },
        "questions_count": quiz_config.TYPICAL_LENGTH,  # «Тест примерно из 24 вопросов» (длина не фиксирована)
        "figure_areas": recs_scoring.figure_areas(profile),  # фигуры по ведущим типам; без них — по тесту или смесь
        "has_quiz": bool(profile.type_scores),  # тест пройден
        "has_exams": profile.has_exams,  # баллы введены
    })
