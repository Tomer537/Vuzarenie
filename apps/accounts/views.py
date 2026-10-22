import logging

from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.hashers import make_password
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.catalog import views as catalog_views
from apps.catalog.models import University
from apps.news import services as news_services
from apps.podbor import services as podbor_services
from apps.quiz import services as quiz_services
from apps.recs import scoring as recs_scoring
from apps.recs.profile import get_profile
from apps.recs.store import get_store

from . import verification
from .mail import send_site_mail
from .forms import (
    AccountDeleteForm,
    CodeForm,
    EmailChangeForm,
    PasswordResetCodeForm,
    PasswordResetRequestForm,
    ProfileForm,
    RegisterForm,
)
from .models import Favorite, User

logger = logging.getLogger(__name__)


def _safe_next(request, default):
    """Куда вернуть пользователя: адрес из ?next=, если он ведёт на наш сайт."""
    next_url = request.POST.get("next") or request.GET.get("next")
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return next_url
    return default


def wanted_state(request, current):
    """Нужное состояние «Нравится» / «В список»: on=1 — отметить, on=0 — снять (форма и like.js шлют то, что видит
    человек). Повтор ничего не ломает: страница, открытая «назад» со старым состоянием, не сделает обратного.
    Без on — переключить, как раньше."""
    on = request.POST.get("on")
    return on == "1" if on in ("0", "1") else not current


def register(request):
    """Шаг 1 регистрации: форма. Аккаунт пока не создаём — сначала код на почту."""
    if request.user.is_authenticated:
        return redirect("profile")

    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            try:
                verification.registration.start(
                    request,
                    email=User.objects.normalize_email(form.cleaned_data["email"]),
                    name=form.cleaned_data["name"],
                    password_hash=make_password(form.cleaned_data["password1"]),
                    next_url=_safe_next(request, ""),
                )
            except Exception:  # почтовый сервер недоступен, неверный пароль от SMTP и т.п.
                logger.exception("Не отправилось письмо с кодом регистрации")
                verification.registration.finish(request)
                form.add_error(None, "Не удалось отправить письмо. Попробуйте позже.")
            else:
                return redirect("register_confirm")
    else:
        form = RegisterForm()

    return render(request, "accounts/register.html", {
        "form": form,
        "next": request.GET.get("next", ""),
    })


def register_confirm(request):
    """Шаг 2: ввод кода из письма. Код верный — создаём аккаунт и входим."""
    if request.user.is_authenticated:
        return redirect("profile")
    pending = verification.registration.get(request)
    if not pending:  # зашли напрямую или сессия истекла
        return redirect("register")

    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ok, error = verification.registration.check(request, form.cleaned_data["code"])
        if ok:
            data = verification.registration.finish(request)
            # Пока человек ждал письмо, почту мог занять кто-то другой
            if User.objects.filter(email__iexact=data["email"]).exists():
                messages.error(request, "Эта почта уже зарегистрирована. Войдите в аккаунт.")
                return redirect("login")
            user = User(email=data["email"], name=data["name"])
            user.password = data["password_hash"]  # уже хеш, set_password не нужен
            user.save()
            # backend указываем явно: пользователь не проходил authenticate()
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            return redirect(data["next_url"] or "home")
        form.add_error("code", error)

    return render(request, "accounts/register_confirm.html", {
        "form": form,
        "email": verification.mask_email(pending["email"]),
        "resend_wait": verification.registration.resend_wait(request),
    })


@require_POST
def register_resend(request):
    """Отправить новый код (не чаще раза в минуту)."""
    if not verification.registration.get(request):
        return redirect("register")
    wait = verification.registration.resend_wait(request)
    if wait:
        messages.error(request, f"Новый код можно запросить через {wait} сек.")
    else:
        try:
            verification.registration.send_new_code(request)
        except Exception:
            messages.error(request, "Не удалось отправить письмо. Попробуйте позже.")
        else:
            messages.success(request, "Новый код отправлен. Предыдущий больше не действует.")
    return redirect("register_confirm")


def password_reset(request):
    """«Забыли пароль», шаг 1: ввод почты."""
    form = PasswordResetRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = User.objects.normalize_email(form.cleaned_data["email"])
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        try:
            # Аккаунта нет — письмо не шлём (silent), но дальше всё выглядит одинаково
            verification.password_reset.start(
                request, email=user.email if user else email, silent=user is None,
            )
        except Exception:
            logger.exception("Не отправилось письмо для сброса пароля")
            verification.password_reset.finish(request)
            form.add_error(None, "Не удалось отправить письмо. Попробуйте позже.")
        else:
            return redirect("password_reset_confirm")
    return render(request, "accounts/password_reset.html", {"form": form})


def password_reset_confirm(request):
    """«Забыли пароль», шаг 2: код из письма + новый пароль."""
    pending = verification.password_reset.get(request)
    if not pending:
        return redirect("password_reset")
    user = User.objects.filter(email__iexact=pending["email"], is_active=True).first()

    form = PasswordResetCodeForm(request.POST or None, user=user)
    if request.method == "POST" and form.is_valid():
        ok, error = verification.password_reset.check(request, form.cleaned_data["code"])
        if ok and user:
            verification.password_reset.finish(request)
            user.set_password(form.cleaned_data["password1"])
            # После смены пароля Django сам выкинет этот аккаунт на других устройствах:
            # в их сессиях хранится хеш от старого пароля
            user.save()
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            return redirect("profile")
        form.add_error("code", error or "Неверный код.")

    return render(request, "accounts/password_reset_confirm.html", {
        "form": form,
        "email": verification.mask_email(pending["email"]),
        "resend_wait": verification.password_reset.resend_wait(request),
    })


@require_POST
def password_reset_resend(request):
    """Новый код для сброса пароля (не чаще раза в минуту)."""
    if not verification.password_reset.get(request):
        return redirect("password_reset")
    wait = verification.password_reset.resend_wait(request)
    if wait:
        messages.error(request, f"Новый код можно запросить через {wait} сек.")
    else:
        try:
            verification.password_reset.send_new_code(request)
        except Exception:
            messages.error(request, "Не удалось отправить письмо. Попробуйте позже.")
        else:
            messages.success(request, "Новый код отправлен. Предыдущий больше не действует.")
    return redirect("password_reset_confirm")


# «Мой список» в профиле: числа по группам шансов (PROMPT 6.8). Первые четыре — всегда, остальные — если не ноль
LIST_GROUPS = [("safe", "надёжно"), ("real", "реально"), ("dream", "мечта"), ("dvi", "с ДВИ")]
LIST_GROUPS_EXTRA = [(("unknown",), "без оценки"), (("low", "unfit"), "не проходят")]


@login_required
def profile(request):
    profile = get_profile(request)
    items = recs_scoring.evaluate_programs(profile)  # все программы со счётом: строки вузов и «Мой список»
    has_areas = bool(profile.interests_on)
    # Понравившиеся вузы — строками как в ленте (includes/_university_line.html), по счёту профиля;
    # у каждого .recs_stats — сколько программ вуза в «Моём списке» (дописывается к строке)
    universities = list(
        University.objects.filter(favorites__user=request.user)
        .annotate(programs_count=Count("programs", distinct=True))
    )
    universities = recs_scoring.rank_universities(universities, items, profile)
    for university in universities:
        university.recs_stats = recs_scoring.university_stats(university, items, profile)
    catalog_views.university_lines(universities, items, has_areas)

    # Тест: сильные типы (лучший первым) — словами через «и» и лучами вспышки
    result = quiz_services.latest_result(request.user)  # последний результат нового теста или None
    top = []
    if result:
        by_code = {t.code: t for t in quiz_services.ranked_types(result.scores)}
        top = [by_code[code] for code in result.top_types if code in by_code]

    exams = profile.exams
    # «Мой список»: группа шанса, потом совпадение с интересами
    saved = recs_scoring.order_saved(podbor_services.saved_items(request.user, profile), profile)
    summary = podbor_services.list_summary(saved)
    if saved:
        summary["hints"] += recs_scoring.saved_hints(profile)
    counts = summary["counts"]
    groups = [{"code": code, "label": label, "count": counts[code]} for code, label in LIST_GROUPS]
    for codes, label in LIST_GROUPS_EXTRA:
        count = sum(counts[code] for code in codes)
        if count:
            groups.append({"code": codes[0], "label": label, "count": count})

    return render(request, "accounts/profile.html", {
        # Верх: результат теста (или None), сильные типы [InterestType с .score], коды для вспышки;
        # есть только результат старого теста — «Тест обновился — пройдите заново» (план адаптивного теста, 7.3)
        "result": result,
        "top": top,
        "top_codes_str": " ".join(t.code for t in top),
        "quiz_outdated": result is None and request.user.quiz_results.exists(),
        # Баллы ЕГЭ: [{"code", "name", "score"}, …], достижения, сумма трёх лучших (как во фразе подбора)
        "exams": podbor_services.exams_list(exams),
        "bonus": exams["bonus"],
        "best_sum": podbor_services.best_three_sum(exams),
        # «Мой список»: программы с шансами (строки как в подборе), числа по группам и подсказки по балансу
        "saved": saved,
        "saved_ids": {i["program"].id for i in saved},
        "saved_summary": summary,
        "list_groups": groups,
        # Вкладка «Вузы»: понравившиеся вузы строками
        "universities": universities,
        "has_areas": has_areas,
        # Новости понравившихся вузов строками: [NewsItem(title, url, published_at, university), …]
        "news": news_services.feed_for_user(request.user),
    })


@login_required
@require_POST
def toggle_favorite(request, slug):
    """Поставить или убрать лайк: on=1 / on=0 (wanted_state), без on — переключить."""
    university = get_object_or_404(University, slug=slug)
    favorites = Favorite.objects.filter(user=request.user, university=university)
    liked = wanted_state(request, favorites.exists())
    if liked:
        Favorite.objects.get_or_create(user=request.user, university=university)
    else:
        favorites.delete()
    if request.headers.get("X-Requested-With") == "fetch":  # like.js: без перезагрузки страницы
        return JsonResponse({"liked": liked})
    return redirect(_safe_next(request, reverse("university_detail", args=[university.slug])))


@login_required
def profile_edit(request):
    """Настройки профиля, «Основное»: имя, город, места, цена.

    Тут же ссылки на остальные настройки: почта, пароль, удаление аккаунта.
    """
    store = get_store(request)
    form = ProfileForm(request.POST or None, instance=request.user, initial=store.get_prefs())
    if request.method == "POST" and form.is_valid():
        form.save()                          # имя → User
        store.set_prefs(**form.prefs())      # город, места, цена → recs.UserPrefs (их читает подбор)
        messages.success(request, "Сохранено.")
        return redirect("profile_edit")      # редирект после POST: F5 не отправит форму второй раз
    return render(request, "accounts/profile_edit.html", {"form": form})


@login_required
def profile_email(request):
    """Смена почты, шаг 1: новая почта + пароль → код на новую почту."""
    form = EmailChangeForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            verification.email_change.start(request, email=form.cleaned_data["email"])
        except Exception:
            logger.exception("Не отправилось письмо для смены почты")
            verification.email_change.finish(request)
            form.add_error(None, "Не удалось отправить письмо. Попробуйте позже.")
        else:
            return redirect("profile_email_confirm")
    return render(request, "accounts/profile_email.html", {"form": form})


@login_required
def profile_email_confirm(request):
    """Смена почты, шаг 2: код из письма. Совпал — меняем почту."""
    pending = verification.email_change.get(request)
    if not pending:
        return redirect("profile_email")

    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ok, error = verification.email_change.check(request, form.cleaned_data["code"])
        if ok:
            data = verification.email_change.finish(request)
            new_email = data["email"]
            if User.objects.filter(email__iexact=new_email).exclude(pk=request.user.pk).exists():
                messages.error(request, "Эта почта уже используется. Укажите другую.")
                return redirect("profile_email")
            old_email = request.user.email
            request.user.email = new_email
            request.user.save(update_fields=["email"])
            # Предупреждаем старую почту: если это не хозяин, он хотя бы узнает
            try:
                send_site_mail(
                    "Почта аккаунта изменена", "accounts/emails/email_changed_notice",
                    {"new_email": new_email}, old_email,
                )
            except Exception:
                pass  # почта уже сменилась, из-за уведомления не падаем
            messages.success(request, "Почта изменена.")
            return redirect("profile_edit")
        form.add_error("code", error)

    return render(request, "accounts/profile_email_confirm.html", {
        "form": form,
        "email": pending["email"],  # своя новая почта — показываем целиком
        "resend_wait": verification.email_change.resend_wait(request),
    })


@login_required
@require_POST
def profile_email_resend(request):
    if not verification.email_change.get(request):
        return redirect("profile_email")
    wait = verification.email_change.resend_wait(request)
    if wait:
        messages.error(request, f"Новый код можно запросить через {wait} сек.")
    else:
        try:
            verification.email_change.send_new_code(request)
        except Exception:
            messages.error(request, "Не удалось отправить письмо. Попробуйте позже.")
        else:
            messages.success(request, "Новый код отправлен. Предыдущий больше не действует.")
    return redirect("profile_email_confirm")


@login_required
def profile_password(request):
    """Смена пароля: старый + новый дважды. Готовая форма Django."""
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        # После смены пароля Django разлогинивает все сессии. Эту — оставляем
        update_session_auth_hash(request, form.user)
        messages.success(request, "Пароль изменён. На других устройствах нужно будет войти заново.")
        return redirect("profile_edit")
    return render(request, "accounts/profile_password.html", {"form": form})


@login_required
def profile_delete(request):
    """Удаление аккаунта. Всё, что связано с пользователем (лайки, список, баллы,
    результаты теста, интересы), удалится каскадом (on_delete=CASCADE в моделях)."""
    form = AccountDeleteForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        user = request.user
        logout(request)  # сначала выходим, потом удаляем
        user.delete()
        return redirect("home")
    return render(request, "accounts/profile_delete.html", {"form": form})


def privacy(request):
    return render(request, "accounts/privacy.html")


def terms(request):
    return render(request, "accounts/terms.html")


def consent(request):
    return render(request, "accounts/consent.html")


CONTACT_EMAIL = "575thomas575@gmail.com"

TEAM = [
    {"name": "Макаров Глеб Сергеевич", "role": "Fullstack-разработчик", "email": "575thomas575@gmail.com"},
    {"name": "Рулев Даниил Андреевич", "role": "Fullstack-разработчик", "email": "daada22030@gmail.com"},
    {"name": "Щербаков Алексей Владимирович", "role": "Оператор баз данных", "email": "algolg76@gmail.com"},
]


def about(request):
    return render(request, "about.html", {"team": TEAM, "contact_email": CONTACT_EMAIL})
