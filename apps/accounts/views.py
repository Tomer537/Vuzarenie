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
        .order_by("-favorites__created_at")
    )
    universities = quiz_services.attach_areas(list(universities))  # цветные метки областей
    result = request.user.quiz_results.first()  # последний результат или None
    exams = podbor_services.get_exams(request)
    saved = podbor_services.saved_items(request.user, exams, result.scores if result else None)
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
        "saved_summary": podbor_services.list_summary(saved),
        # Новости лайкнутых вузов: [NewsItem(title, url, published_at, summary, university), …]
        "news": news_services.feed_for_user(request.user),
    }
    if context["result"]:
        context.update(quiz_services.result_context(context["result"].scores))
        context["figure_areas"] = quiz_services.result_area_codes(context["result"].scores)
        direction, programs = quiz_services.promising_direction(request.user, context["areas"])
        context["promising"] = direction
        context["promising_programs"] = programs
        # Тип области направления — для цветной точки
        area = quiz_services.area_for_direction(direction.code, context["areas"]) if direction else None
        context["promising_type_code"] = area.type_code if area else None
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
