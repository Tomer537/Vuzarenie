from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, render

from apps.comments.forms import CommentForm
from apps.comments.models import Comment
from apps.quiz import services as quiz_services

from .models import University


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
    programs = (
        university.programs
        .select_related("direction")
        .prefetch_related("scores")
        .order_by("direction__code", "name")
    )
    return render(request, "catalog/university_detail.html", {
        "university": university,
        "programs": programs,
        "liked_ids": _liked_ids(request),
        "comments": _comments_for(university),
        "comment_form": CommentForm(),
    })


def feed(request):
    universities = _with_counts(University.objects.all())
    context = {"liked_ids": _liked_ids(request), "personalized": False}

    scores = quiz_services.get_scores(request)  # последний результат теста или None
    if scores:
        universities, top = quiz_services.personalize_feed(universities, scores)
        context.update(personalized=True, top=top)

    context["universities"] = universities
    return render(request, "catalog/feed.html", context)


def home(request):
    universities = _with_counts(University.objects.all()).order_by("-programs_count", "name")[:6]
    return render(request, "home.html", {
        "universities": universities,
        "liked_ids": _liked_ids(request),
    })
