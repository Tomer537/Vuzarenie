import random
from collections import defaultdict
from urllib.parse import urlencode

from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from apps.catalog import labels
from apps.comments import views as comments
from apps.comments.forms import CommentForm
from apps.comments.models import Comment
from apps.news import services as news_services
from apps.quiz import services as quiz_services
from apps.quiz.models import InterestType
from apps.podbor import services as podbor_services
from apps.quiz import config as quiz_config
from apps.recs import scoring as recs_scoring
from apps.recs.profile import get_profile
from apps.recs import weights
from apps.recs.weights import SUITABLE_GROUPS
from apps.scores.services import SPARK, score_chart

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


def _comment_forms(request, university):
    """Форма отзыва и ответы: неотправленный текст (короткий, лимит) возвращается в ту же форму — в отзыв
    (comment_form) или в «Ответить» исходного отзыва (reply_draft); лимит за час исчерпан — comment_limit: поля
    только для чтения, кнопки неактивны, над формой LIMIT_MESSAGE."""
    draft = comments.pop_draft(request, university)
    limit = request.user.is_authenticated and comments.over_limit(request.user)
    form = CommentForm(initial={"text": draft["text"]} if draft and not draft["parent"] else None)
    if limit:
        form.fields["text"].widget.attrs["readonly"] = True
    return {
        "comment_form": form,
        "reply_draft": draft if draft and draft["parent"] else None,
        "comment_limit": limit,
        "comment_limit_message": comments.LIMIT_MESSAGE,
    }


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
# Начала полных причин, которые в подробностях ничего не добавляют к короткой подписи строки
NOTHING_TO_SAY = ("Нет проходных баллов", "Вуз ещё не указал предметы")
# «Проходной по годам» в раскрытой строке: числами — последние четыре года, иначе ряд не помещается в колонку
YEARS_SHOWN = 4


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


def group_by_faculty(programs, profile):
    """Программы по факультетам — оглавление страницы вуза. Внутри факультета программы как пришли (по счёту профиля).
    Порядок факультетов: сначала те, где есть подходящие программы (больше подходящих — выше, при равенстве по алфавиту),
    потом остальные (position, сокращение). Программы без факультета — последней группой с faculty=None.
    Ни у одной программы нет факультета → None: шаблон покажет плоский список.

    У каждой программы должен быть .item (evaluate_programs). К группе дописываются:
      count      — число программ;
      fit_count  — сколько программ подходит этому человеку (is_fit): «2 из 4 подходят»;
      open       — папка открыта сразу: только когда она одна. Остальные закрыты (с JS; без JS открыты все),
                   их открывает клик или ссылка на программу #program-<id> (tabs.js).
    """
    if not any(p.faculty_id for p in programs):
        return None
    groups = {}
    for program in programs:
        groups.setdefault(program.faculty, []).append(program)
    result = []
    for f in sorted((f for f in groups if f is not None), key=lambda f: (f.position, f.short_name or f.name, f.name)):
        result.append({
            "faculty": f,
            "programs": groups[f],
            "count": len(groups[f]),
            "fit_count": sum(is_fit(p.item, profile) for p in groups[f]),
        })
    # Подходящие — наверх; sorted устойчив, остальные остаются в прежнем порядке
    result.sort(key=lambda g: (-g["fit_count"], f"{g['faculty'].short_name} {g['faculty'].name}".lower())
                if g["fit_count"] else (0, ""))
    if None in groups:
        result.append({
            "faculty": None,
            "programs": groups[None],
            "count": len(groups[None]),
            "fit_count": sum(is_fit(p.item, profile) for p in groups[None]),
        })
    for group in result:
        group["open"] = len(result) == 1
    return result


def _prepare_row(program, has_scores):
    """Что строке программы нужно сверх item и chart (score_chart размера SPARK). Всё из уже загруженного
    (prefetch), без запросов. Число справа и подпись к нему строка берёт из item (components/_pscore.html).

      form_note  — форма обучения строчными, только если не очная (иначе None);
      years      — «Проходной по годам»: [{"year", "score"}] бюджета, а нет бюджета — платного, по возрастанию,
                   последние YEARS_SHOWN лет (линия — по всем годам);
      years_paid — линия по платному (бюджетных проходных нет): в подписи «, платное»;
      spark      — точки линии 100×38 по этим годам ("" — меньше двух лет);
      paid       — {"year", "score"} последний платный проходной, если линия — бюджет (иначе None);
      places     — {"year", "places"} бюджетные места последнего года, где они известны, или None;
      how        — «Как посчитали»: предметы, вошедшие в сумму человека, достижения и сумма (только с баллами);
      show_exams — «Что сдавать»: предметы с минимальными баллами, если они указаны или нужен полный текст причины;
      show_problem — полный текст причины (item["problem"]), если он говорит больше подписи у числа;
      has_details — есть что раскрыть: нет — строка без <details>.
    """
    item, chart = program.item, program.chart
    program.form_note = (
        program.get_study_form_display().lower() if program.study_form != Program.StudyForm.FULL_TIME else None
    )
    history = {line["label"]: line["values"] for line in chart["history"]}
    main = "бюджет" if "бюджет" in history else "платное"
    program.years = history.get(main, [])[-YEARS_SHOWN:]
    program.years_paid = main == "платное" and bool(program.years)
    program.spark = chart["budget_points"] if main == "бюджет" else chart["paid_points"]
    program.paid = history["платное"][-1] if main == "бюджет" and "платное" in history else None
    program.places = next(
        ({"year": row["year"], "places": row["places"]} for row in chart["table"] if row["places"]), None,
    )
    program.how = (
        {"parts": item["exam_parts"], "bonus": item["bonus"], "total": item["total"]}
        if has_scores and item["exam_parts"] and item["total"] is not None else None
    )
    subjects = program.subjects.all()
    program.has_min_scores = any(ps.min_score for ps in subjects)
    # Полный текст причины — только если он говорит больше короткой подписи; «нет проходных» и «предметы не указаны»
    # строка уже сказала сама
    program.show_problem = bool(
        has_scores and item["problem"] and item["problem"] != item["short"]
        and not item["problem"].startswith(NOTHING_TO_SAY)
    )
    program.show_exams = bool(subjects) or program.show_problem
    program.has_details = bool(
        program.years or program.places or program.show_exams or program.description
        or program.tuition_fee or program.how
    )


def university_detail(request, slug):
    university = get_object_or_404(_with_counts(University.objects.all()), slug=slug)
    profile = get_profile(request)
    # Программы вуза по счёту из профиля: интересы, список, лайк, шанс (план, 4.5)
    items = recs_scoring.evaluate_programs(
        profile, podbor_services.programs_queryset().filter(university=university),
    )
    has_scores = profile.has_exams  # баллы ЕГЭ введены (как в подборе): у числа подпись с запасом или нехваткой
    programs = []
    for item in items:
        program = item["program"]
        program.item = item
        # Линия 100×38 «Проходной по годам» в раскрытой строке (PROMPT 6.7)
        program.chart = score_chart(program.scores.all(), size=SPARK)
        _prepare_row(program, has_scores)
        programs.append(program)

    # Абзац под названием: в областях человека (как в ленте вузов — отмеченные области) и где баллов хватает
    has_areas = bool(profile.interests_on)
    mine = [i for i in items if i["marked"]]
    summary = labels.uni_summary(
        len(items), len(mine), sum(i["group"] in ENOUGH_GROUPS for i in mine), has_areas, has_scores,
    )
    return render(request, "catalog/university_detail.html", {
        "university": university,
        "programs": programs,
        "summary": summary,  # {"lead", "rest", "ask_exams"} — labels.uni_summary
        # Вкладка «Программы»: у вуза есть факультеты — раскрывающиеся папки, нет — плоский список.
        # [{"faculty": Faculty или None («Другие программы»), "programs", "count", "fit_count", "open"}];
        # None — ни одна программа не привязана к факультету
        "program_groups": group_by_faculty(programs, profile),
        "has_scores": has_scores,
        "saved_ids": profile.saved_program_ids,  # «В список» / «В списке» (для гостя пусто)
        "liked_ids": profile.liked_university_ids,
        "comments": _comments_for(university),
        **_comment_forms(request, university),
        # Вкладка «Новости»: опубликованные новости вуза строками, новые сверху. Сразу 9, дальше
        # «Показать ещё» по 12 (podbor-more.js). [NewsItem(id, title, url, published_at, summary)]
        "news": news_services.for_university(university, limit=49),
        # Вкладка «Фото»: [UniversityPhoto]; адрес картинки — photo.src (свой файл или ссылка на Яндекс).
        # Пусто — фото ещё не собраны (python manage.py fetch_photos), вкладки нет.
        # Битые (is_broken, ставят fetch_photos / check_photos) не отдаём: «Фото N» сразу точное
        "photos": university.photos.filter(is_visible=True, is_broken=False),
    })


ENOUGH_GROUPS = ("safe", "real")  # «баллов хватает» для сортировки «По вашим баллам»
FEED_SORTS = ("score", "alpha")


def _feed_stats(items):
    """По вузам за один проход по уже оценённым программам (без запроса на каждый вуз):
    {university_id: {"mine": программ в областях человека, "fit": из них надёжно или реально,
    "min_mine": самый низкий проходной в его областях, "min_all": самый низкий проходной вообще}}."""
    stats = defaultdict(lambda: {"mine": 0, "fit": 0, "min_mine": None, "min_all": None})
    for item in items:
        row = stats[item["university"].id]
        score = item["place"]["score"] if item["place"] else None
        if score is not None:
            row["min_all"] = score if row["min_all"] is None else min(row["min_all"], score)
        if item["marked"]:
            row["mine"] += 1
            if item["group"] in ENOUGH_GROUPS:
                row["fit"] += 1
            if score is not None:
                row["min_mine"] = score if row["min_mine"] is None else min(row["min_mine"], score)
    return stats


def _set_line_numbers(university, row, has_areas):
    """Числа строки вуза (includes/_university_line.html) из строки _feed_stats."""
    university.in_areas = row["mine"]
    university.fit = row["fit"]
    # Число справа: самый низкий проходной в областях человека (без областей — по всем программам вуза)
    university.min_score = row["min_mine"] if has_areas else row["min_all"]


def university_lines(universities, items, has_areas):
    """Строки вузов вне ленты (понравившиеся в профиле): те же числа, что в ленте, из уже оценённых программ
    (items — evaluate_programs), без запросов. У вузов должен быть .programs_count. Возвращает тот же список."""
    stats = _feed_stats(items)
    for university in universities:
        _set_line_numbers(university, stats[university.id], has_areas)
    return universities


def _search_words(query):
    """Слова поиска вузов: без регистра и «ё», как в feed-search.js."""
    return query.lower().replace("ё", "е").split()


def _search_matches(university, words):
    """Все слова есть в сокращении, названии или городе вуза (поиск без JS; с JS ищет feed-search.js)."""
    text = f"{university.short_name} {university.name} {university.city}".lower().replace("ё", "е")
    return all(word in text for word in words)


def feed(request):
    """Вузы (docs/redesign-v5/PROMPT.md, 6.6): фраза-фильтр «Вузы по [вашим областям | всем областям] в [городе]»,
    сортировка «По вашим баллам» / «По алфавиту» и строки вузов.

    GET: city — город (нет в базе — любой); mine=0 — все вузы, иначе при отмеченных областях только вузы с программами
    по ним; sort=score|alpha — «По вашим баллам» есть, только когда введены баллы, иначе по алфавиту;
    q — поиск из шапки. Строки не прячем из выдачи, а помечаем (.search_miss → hidden): без JS видны только
    найденные, с JS feed-search.js снимает пометку и ищет сам — после очистки поиска виден весь список."""
    profile = get_profile(request)
    cities = podbor_services.program_cities()  # только города, где есть программы
    city = request.GET.get("city", "")
    if city not in cities:
        city = ""
    has_areas = bool(profile.interests_on)
    mine = has_areas and request.GET.get("mine") != "0"
    sortable = profile.has_exams
    sort = request.GET.get("sort") if request.GET.get("sort") in FEED_SORTS else "score"
    if not sortable:
        sort = "alpha"
    search = request.GET.get("q", "").strip()
    words = _search_words(search)

    stats = _feed_stats(recs_scoring.evaluate_programs(profile))
    universities = []
    for university in _with_counts(University.objects.all()):
        row = stats[university.id]
        if city and university.city != city or mine and not row["mine"]:
            continue
        _set_line_numbers(university, row, has_areas)
        university.search_miss = bool(words) and not _search_matches(university, words)
        universities.append(university)

    def name(university):
        return (university.short_name or university.name).lower()

    # Вузы без программ — в конце списка при обеих сортировках
    if sort == "score":
        # Больше программ в ваших областях, где баллов хватает, потом ниже самый низкий проходной
        universities.sort(key=lambda u: (
            not u.programs_count, -u.fit, u.min_score if u.min_score is not None else float("inf"), name(u)))
    else:
        universities.sort(key=lambda u: (not u.programs_count, name(u)))

    def link(**changes):
        params = {"city": city, "mine": "" if mine or not has_areas else "0", "sort": sort if sortable else "",
                  "q": search, **changes}
        query = urlencode([(k, v) for k, v in params.items() if v])
        return f"{reverse('feed')}?{query}" if query else reverse("feed")

    return render(request, "catalog/feed.html", {
        "universities": universities,  # у каждого .programs_count, .in_areas, .fit, .min_score
        "cities": cities,
        "city_options": [("", "Любой город")] + [(c, c) for c in cities],  # абзац вариантов в панели «Город»
        "mine_options": [("1", "по вашим областям"), ("0", "по всем областям")],  # «Какие вузы показать»
        "city": city,
        "sentence_city": labels.city_in(city),
        "has_areas": has_areas,
        "mine": mine,
        "sortable": sortable,
        "sort": sort,
        "sort_links": {"score": link(sort="score"), "alpha": link(sort="alpha")},
        "here": link(),  # адрес этого выбора без пустых параметров — для history.replaceState (live-filter.js)
        "query": search,
        "found": sum(not u.search_miss for u in universities) if words else None,  # без JS: «Найдено N вузов»
    })


def _type_tiles(areas, types, lead_types):
    """Шесть типов для гайда: название, короткая фраза (6.4), области, число программ и ссылка в подбор.

    areas — top_areas (только области с программами); у типа без таких областей строки нет."""
    by_type = {}
    for a in areas:
        by_type.setdefault(a["type_code"], []).append(a)
    tiles = []
    for t in types:
        mine = by_type.get(t.code)
        if not mine:
            continue
        tiles.append({
            "code": t.code,
            "name": t.name,
            "phrase": labels.TYPE_PHRASES.get(t.code, ""),  # «разбираться, как всё устроено» (PROMPT 6.4)
            "areas": mine,
            "programs_count": sum(a["programs_count"] for a in mine),
            "marked": t.code in lead_types,
            "url": f"{reverse('podbor')}?{urlencode([('areas', a['code']) for a in mine] + [('only_areas', 'on')])}",
        })
    return tiles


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


def _guide_universities(profile, items):
    """Вузы для главы «Вузы» в инструкции: каждый раз случайные, чтобы не показывать одни и те же.
    Есть тест или баллы — выбираем из GUIDE_POOL лучших по профилю, иначе из всех вузов с программами.
    items — уже оценённые программы (evaluate_programs)."""
    universities = list(_with_counts(University.objects.all()).filter(programs_count__gt=0))
    if profile.type_scores or profile.has_exams:
        universities = recs_scoring.rank_universities(universities, items, profile)[:GUIDE_POOL]
    return random.sample(universities, min(GUIDE_UNIVERSITIES, len(universities)))


def home(request):
    """Главная (docs/redesign-v5/PROMPT.md, 6.2): заголовок со вспышкой, абзац и выбор областей.

    Области — абзацем в порядке базы (как в фильтре подбора, только те, где есть программы: иначе подбор
    отклонил бы область). Отмечены сохранённые интересы — и у вошедшего, и у гостя (сессия): это его выбор.
    Форма уходит POST на interests_save: выбор сохраняется «Моими областями», потом /podbor/?areas=…&only_areas=on."""
    profile = get_profile(request)
    order = {area.code: i for i, area in enumerate(profile.all_areas)}  # all_areas — по pk, как в базе
    areas = sorted(podbor_services.area_options(), key=lambda a: order.get(a["code"], len(order)))
    for area in areas:
        area["marked"] = area["code"] in profile.interests_on
    marked = [a for a in areas if a["marked"]]
    return render(request, "home.html", {
        # [{"code", "name", "type_code", "programs_count", "marked"}, …]
        "areas": areas,
        "marked_count": len(marked),
        "marked_programs": sum(a["programs_count"] for a in marked),
        # Типы отмеченных областей — горящие лучи вспышки в заголовке (по порядку R-I-A-S-E-C задаёт flash.js)
        "lit_types": " ".join(dict.fromkeys(a["type_code"] for a in marked if a["type_code"])),
        "has_quiz": bool(profile.type_scores),  # «Мой результат» вместо «Не знаю, пройти тест»
    })


def guide(request):
    profile = get_profile(request)
    direction_codes = list(Program.objects.values_list("direction__code", flat=True))
    areas = quiz_services.top_areas(direction_codes, profile.all_areas, n=None, marked=profile.interests_on)
    types = list(InterestType.objects.all())

    items = recs_scoring.evaluate_programs(profile)
    summary = _result_summary(items) if profile.has_exams else None
    # Глава «Вузы»: строки как в ленте (includes/_university_line.html) — с числами из тех же оценённых программ
    has_areas = bool(profile.interests_on)
    samples = university_lines(_guide_universities(profile, items), items, has_areas)

    return render(request, "guide.html", {
        "summary": summary,  # None, пока баллы не введены
        "groups": [g for g in podbor_services.GROUPS if g[0] != "dvi"],  # глава «Подбор» для гостя: (код, название, подсказка)
        "samples": samples,
        "has_areas": has_areas,
        "saved_ids": profile.saved_program_ids,  # «В список» / «В списке» у трёх лучших программ
        "type_tiles": _type_tiles(areas, types, profile.lead_types),
        "news": news_services.latest_mixed(),
        "questions_count": quiz_config.TYPICAL_LENGTH,  # «Тест примерно из 24 вопросов» (длина не фиксирована)
        "has_quiz": bool(profile.type_scores),  # тест пройден
        "has_exams": profile.has_exams,  # баллы введены
    })
