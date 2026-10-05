from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, render

from apps.comments.forms import CommentForm
from apps.comments.models import Comment
from apps.news import services as news_services
from apps.quiz import services as quiz_services
from apps.podbor import services as podbor_services
from apps.quiz import config as quiz_config
from apps.recs import scoring as recs_scoring
from apps.recs.profile import get_profile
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


def group_by_faculty(programs):
    """Программы по факультетам: факультеты по порядку (position, сокращение), внутри — как пришли
    (по счёту профиля). Программы без факультета — последней группой с faculty=None.
    Ни у одной программы нет факультета → None: шаблон покажет плоский список."""
    if not any(p.faculty_id for p in programs):
        return None
    groups = {}
    for program in programs:
        groups.setdefault(program.faculty, []).append(program)
    order = sorted(
        (f for f in groups if f is not None),
        key=lambda f: (f.position, f.short_name or f.name, f.name),
    )
    result = [{"faculty": f, "programs": groups[f]} for f in order]
    if None in groups:
        result.append({"faculty": None, "programs": groups[None]})
    return result


def university_detail(request, slug):
    university = get_object_or_404(_with_counts(University.objects.all()), slug=slug)
    profile = get_profile(request)
    # Программы вуза по счёту из профиля: интересы, список, лайк, шанс (план, 4.5)
    items = recs_scoring.evaluate_programs(
        profile, podbor_services.programs_queryset().filter(university=university),
    )
    programs = []
    for item in items:
        program = item["program"]
        # Данные графика и таблицы баллов (визуальный план v3, 10 и 12.11)
        program.chart = score_chart(program.scores.all())
        program.type_code = item["type_code"]  # цветная точка в списке программ
        programs.append(program)

    university_areas = quiz_services.top_areas([p.direction.code for p in programs], profile.all_areas, n=2)
    # Вкладка «Программы»: у вуза есть факультеты — раскрывающиеся списки, нет — плоский список
    program_groups = group_by_faculty(programs)
    return render(request, "catalog/university_detail.html", {
        "university": university,
        "programs": programs,
        # [{"faculty": Faculty или None («Другие программы»), "programs": [...]}];
        # None — ни одна программа не привязана к факультету, вкладка как раньше
        "program_groups": program_groups,
        "university_areas": university_areas,  # [{"code", "name", "type_code", "programs_count"}]
        "figure_areas": [a["code"] for a in university_areas],
        "liked_ids": profile.liked_university_ids,
        "comments": _comments_for(university),
        "comment_form": CommentForm(),
        # Крупное число с мини-графиком в шапке вуза (визуальный план v3, 13):
        # программа вуза с лучшим счётом среди тех, у кого есть проходные (карта кода, Р7)
        "featured": recs_scoring.featured(items),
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


def feed(request):
    profile = get_profile(request)
    items = recs_scoring.evaluate_programs(profile)  # все программы со счётом по профилю
    # Вуз витрины первым, остальные по счёту вуза (план, 4.6)
    universities, featured = recs_scoring.showcase(list(_with_counts(University.objects.all())), items, profile)

    scores = profile.type_scores  # последний результат теста или None
    context = {
        "liked_ids": profile.liked_university_ids,
        "personalized": bool(scores),  # тест пройден: карточка «Ваш результат» с полосами
        "has_signals": profile.has_signals,  # есть интересы, тест, список, лайки или баллы: своя подпись
        # метки областей в карточках
        "universities": quiz_services.attach_areas(universities, areas=profile.all_areas),
        # Первая карточка выделена: программа с лучшим счётом среди тех, у кого есть проходные
        "featured": featured,
        "featured_type_code": recs_scoring.featured_type_code(featured, profile),  # цвет карточки или None
        "figure_areas": recs_scoring.figure_areas(profile),
        "lead_types": profile.lead_types,  # цвет полос «Ваши интересы»: все типы с отмеченными областями
        "lead_areas": profile.lead_areas,  # цвет меток областей: все отмеченные области
    }
    if scores:
        types = quiz_services.ranked_types(scores)  # все шесть с .score для полос «Ваш результат»
        context["types"] = types
        # Заголовок «Ваши интересы»: все ведущие типы в порядке полос («Практик, исследователь и творец»)
        context["lead_title"] = recs_scoring.lead_title(profile.lead_types, {t.code: t.name for t in types})
    return render(request, "catalog/feed.html", context)


def home(request):
    profile = get_profile(request)
    items = recs_scoring.evaluate_programs(profile)
    # Первая карточка — вуз витрины, «Ещё вузы» — следующие пять по счёту
    universities, featured = recs_scoring.showcase(list(_with_counts(University.objects.all())), items, profile)
    universities = quiz_services.attach_areas(universities[:6], areas=profile.all_areas)
    # Блок «Области в базе»: сначала «Мои интересы» по весу, потом остальные (больше программ — выше)
    direction_codes = list(Program.objects.values_list("direction__code", flat=True))
    areas = quiz_services.top_areas(direction_codes, profile.all_areas, n=None)
    return render(request, "home.html", {
        "universities": universities,
        "featured": featured,
        "featured_type_code": recs_scoring.featured_type_code(featured, profile),  # цвет карточки или None
        "areas": recs_scoring.order_areas(areas, profile),
        "questions_count": quiz_config.TYPICAL_LENGTH,  # «Тест примерно из 24 вопросов» (длина не фиксирована)
        "liked_ids": profile.liked_university_ids,
        "figure_areas": recs_scoring.figure_areas(profile),  # фигуры по ведущим типам; без них — по тесту или смесь
        "has_quiz": bool(profile.type_scores),  # тест пройден → карточки «Пройти тест» нет
        "has_exams": profile.has_exams,  # баллы введены → кнопка «Открыть подбор»
        "lead_types": profile.lead_types,  # ведущие типы профиля
        "lead_areas": profile.lead_areas,  # цвет меток вуза: все отмеченные области
    })
