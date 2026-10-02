from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, render

from apps.comments.forms import CommentForm
from apps.comments.models import Comment
from apps.news import services as news_services
from apps.podbor import services as podbor_services
from apps.quiz import services as quiz_services
from apps.quiz.models import Question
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


def university_detail(request, slug):
    university = get_object_or_404(_with_counts(University.objects.all()), slug=slug)
    programs = list(
        university.programs
        .select_related("direction")
        .prefetch_related("scores", "subjects__subject")
        .order_by("direction__code", "name")
    )
    areas = quiz_services.all_areas()
    for program in programs:
        # Данные графика и таблицы баллов (визуальный план v3, 10 и 12.11)
        program.chart = score_chart(program.scores.all())
        area = quiz_services.area_for_direction(program.direction.code, areas)
        program.type_code = area.type_code if area else None  # цветная точка в списке программ

    university_areas = quiz_services.top_areas([p.direction.code for p in programs], areas, n=2)
    return render(request, "catalog/university_detail.html", {
        "university": university,
        "programs": programs,
        "university_areas": university_areas,  # [{"code", "name", "type_code", "programs_count"}]
        "figure_areas": [a["code"] for a in university_areas],
        "liked_ids": _liked_ids(request),
        "comments": _comments_for(university),
        "comment_form": CommentForm(),
        # Крупное число с мини-графиком в шапке вуза (визуальный план v3, 13)
        "featured": quiz_services.featured_program(university, quiz_services.get_scores(request)),
        # Вкладка «Новости»: опубликованные новости вуза, новые сверху
        # [NewsItem(title, url, published_at, summary)]
        "news": news_services.for_university(university, limit=9),
    })


def feed(request):
    universities = _with_counts(University.objects.all())
    context = {"liked_ids": _liked_ids(request), "personalized": False}

    scores = quiz_services.get_scores(request)  # последний результат теста или None
    if scores:
        universities, top = quiz_services.personalize_feed(universities, scores)
        # types — все шесть типов с .score для полос блока «Ваш результат»
        context.update(personalized=True, top=top, types=quiz_services.ranked_types(scores))

    universities = quiz_services.attach_areas(list(universities))  # метки областей в карточках
    context.update(
        universities=universities,
        # Первая карточка выделена: лучшая подходящая программа и мини-график
        featured=quiz_services.featured_program(universities[0], scores) if universities else None,
        figure_areas=quiz_services.result_area_codes(scores),
    )
    return render(request, "catalog/feed.html", context)


def home(request):
    universities = list(
        _with_counts(University.objects.all()).order_by("-programs_count", "name")[:6]
    )
    quiz_services.attach_areas(universities)
    scores = quiz_services.get_scores(request)  # после теста вуз-фаворит покажет подходящую программу
    # Блок «Области в базе»: все области, по которым есть программы, больше программ — выше
    direction_codes = list(Program.objects.values_list("direction__code", flat=True))
    return render(request, "home.html", {
        "universities": universities,
        "featured": quiz_services.featured_program(universities[0], scores) if universities else None,
        "areas": quiz_services.top_areas(direction_codes, quiz_services.all_areas(), n=None),
        "questions_count": Question.objects.filter(is_active=True).count(),  # «24 вопроса»
        "liked_ids": _liked_ids(request),
        "figure_areas": quiz_services.result_area_codes(scores),  # фигуры по интересам; без теста — []
        "has_exams": bool(podbor_services.get_exams(request)["scores"]),  # баллы введены → кнопка «Открыть подбор»
    })
