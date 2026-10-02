from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.catalog.models import University
from apps.news import services as news_services
from apps.podbor import services as podbor_services
from apps.quiz import services as quiz_services
from apps.recs import scoring as recs_scoring
from apps.recs.profile import get_profile

from .forms import ProfileForm, RegisterForm
from .models import Favorite


def _safe_next(request, default):
    """Куда вернуть пользователя: адрес из ?next=, если он ведёт на наш сайт."""
    next_url = request.POST.get("next") or request.GET.get("next")
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return next_url
    return default


def register(request):
    if request.user.is_authenticated:
        return redirect("profile")

    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)  # сразу входим, чтобы не вводить пароль ещё раз
            return redirect(_safe_next(request, "profile"))
    else:
        form = RegisterForm()

    return render(request, "accounts/register.html", {
        "form": form,
        "next": request.GET.get("next", ""),
    })


@login_required
def profile(request):
    universities = (
        University.objects
        .filter(favorites__user=request.user)
        .annotate(
            programs_count=Count("programs", distinct=True),
            comments_count=Count("comments", filter=Q(comments__status="published"), distinct=True),
        )
    )
    profile = get_profile(request)
    items = recs_scoring.evaluate_programs(profile)  # все программы со счётом: вузы и перспективное
    # Избранные вузы по счёту; у каждого строка «В списке: N · подходящих: M» (план, 5)
    universities = recs_scoring.rank_universities(list(universities), items, profile)
    for university in universities:
        university.recs_stats = recs_scoring.university_stats(university, items, profile)
    universities = quiz_services.attach_areas(universities, areas=profile.all_areas)  # цветные метки областей
    result = request.user.quiz_results.first()  # последний результат или None
    exams = profile.exams
    # «Мой список»: группа шанса, потом совпадение с интересами
    saved = recs_scoring.order_saved(podbor_services.saved_items(request.user, profile), profile)
    summary = podbor_services.list_summary(saved)
    if saved:
        summary["hints"] += recs_scoring.saved_hints(profile)
    perspective = recs_scoring.perspective(items, profile)  # план, 6.3
    context = {
        "universities": universities,
        "liked_ids": {u.id for u in universities},
        "result": result,
        # Баллы ЕГЭ: [{"code", "name", "score"}, …], сумма без достижений, достижения
        "exams": podbor_services.exams_list(exams),
        "exams_total": sum(exams["scores"].values()),
        "bonus": exams["bonus"],
        "is_estimate": exams["is_estimate"],
        # «Мой список»: программы с шансами (как карточки подбора) и подсказки по балансу
        "saved": saved,
        "saved_ids": {i["program"].id for i in saved},
        "saved_summary": summary,
        # Новости лайкнутых вузов: [NewsItem(title, url, published_at, summary, university), …]
        "news": news_services.feed_for_user(request.user),
        # «Перспективное направление» (план, 6.3). promising_mode: look — «Стоит посмотреть»,
        # confirm — «Уже в вашем списке», none — программ нет, empty — сигналов нет.
        "promising": perspective["direction"],
        "promising_programs": [perspective["item"]["program"]] if perspective["item"] else [],
        "promising_type_code": perspective["item"]["type_code"] if perspective["item"] else None,
        "promising_mode": perspective["mode"],
        "promising_reasons": perspective["reasons"],
        "lead_types": profile.lead_types,  # цвет меток областей и полос «Результат теста»
        "figure_areas": recs_scoring.figure_areas(profile),
    }
    if result:
        context["types"] = quiz_services.ranked_types(result.scores)  # полосы «Результат теста»
    return render(request, "accounts/profile.html", context)


@login_required
@require_POST
def toggle_favorite(request, slug):
    """Поставить лайк, если его нет, или убрать, если есть."""
    university = get_object_or_404(University, slug=slug)
    favorite, created = Favorite.objects.get_or_create(user=request.user, university=university)
    if not created:
        favorite.delete()
    return redirect(_safe_next(request, reverse("university_detail", args=[university.slug])))


@login_required
def profile_edit(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("profile")
    return render(request, "accounts/profile_edit.html", {"form": form})


def privacy(request):
    return render(request, "accounts/privacy.html")
