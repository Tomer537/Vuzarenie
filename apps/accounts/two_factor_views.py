import logging

from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from django.views.decorators.debug import sensitive_post_parameters

from . import two_factor, verification
from .forms import CodeForm, LoginForm

logger = logging.getLogger(__name__)


class TwoFactorLoginView(LoginView):
    template_name = "registration/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        user = form.get_user()
        self.request.session.pop(two_factor.SESSION_KEY, None)
        if not user.two_factor_enabled:
            return super().form_valid(form)
        self.request._login_throttle_success = True  # valid password; code has its own atomic budget
        try:
            self.request.session.cycle_key()
            two_factor.start(self.request, user, "login", self.get_success_url(), user.backend)
        except two_factor.CodeWait as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        except Exception:
            logger.exception("Could not send second-factor login email")
            form.add_error(None, "Не удалось отправить письмо. Попробуйте ещё раз чуть позже.")
            return self.form_invalid(form)
        # No login(), session auth keys or user_logged_in signals until the code is verified.
        return redirect("login_two_factor")


@login_required
@require_POST
def settings_start(request):
    purpose = "disable" if request.user.two_factor_enabled else "enable"
    try:
        two_factor.start(request, request.user, purpose)
    except two_factor.CodeWait as error:
        messages.error(request, str(error))
        return redirect("profile_edit")
    except Exception:
        logger.exception("Could not send second-factor settings email")
        messages.error(request, "Не удалось отправить письмо. Попробуйте ещё раз чуть позже.")
        return redirect("profile_edit")
    return redirect("profile_two_factor_confirm")


def _confirm(request, purpose):
    challenge = two_factor.pending(request, purpose)
    fallback = "login" if purpose == "login" else "profile_edit"
    if challenge is None:
        request.session.pop(two_factor.SESSION_KEY, None)
        return redirect(fallback)
    form = CodeForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        # Count every submitted value, including malformed codes, in the atomic budget.
        code = form.cleaned_data["code"] if form.is_valid() else ""
        user, error = two_factor.verify(request, purpose, code)
        if user:
            data = request.session.pop(two_factor.SESSION_KEY)
            if purpose == "login":
                login(request, user, backend=data["backend"])
                target = data.get("next", "")
                if not url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
                    target = reverse("profile")
                return redirect(target or reverse("profile"))
            update_session_auth_hash(request, user)
            request._login_throttle_success = True
            messages.success(request, "Двухфакторная аутентификация включена." if purpose == "enable"
                             else "Двухфакторная аутентификация отключена.")
            return redirect("profile_edit")
        if not form.errors:
            form.add_error("code", error)
    return render(request, "accounts/two_factor_confirm.html", {
        "form": form, "email": verification.mask_email(challenge.email),
        "heading": two_factor.TITLES[purpose], "purpose": purpose,
        "resend_wait": two_factor.resend_wait(challenge),
        "resend_url": reverse("login_two_factor_resend" if purpose == "login" else "profile_two_factor_resend"),
        "cancel_url": reverse(fallback),
    })


@never_cache
@sensitive_post_parameters("code")
def login_confirm(request):
    if request.user.is_authenticated:
        return redirect("profile")
    return _confirm(request, "login")


@never_cache
@login_required
@sensitive_post_parameters("code")
def settings_confirm(request):
    purpose = "disable" if request.user.two_factor_enabled else "enable"
    return _confirm(request, purpose)


def _resend(request, purpose):
    challenge = two_factor.pending(request, purpose)
    fallback = "login" if purpose == "login" else "profile_edit"
    confirm = "login_two_factor" if purpose == "login" else "profile_two_factor_confirm"
    if challenge is None:
        return redirect(fallback)
    data = request.session[two_factor.SESSION_KEY]
    try:
        two_factor.start(request, challenge.user, purpose, data.get("next", ""), data["backend"], resend=True)
    except two_factor.CodeWait as error:
        messages.error(request, str(error))
    except Exception:
        logger.exception("Could not resend second-factor email")
        messages.error(request, "Не удалось отправить письмо. Попробуйте ещё раз чуть позже.")
        return redirect(fallback)
    else:
        messages.success(request, "Мы отправили новый код. Прежний больше не действует.")
    return redirect(confirm)


@require_POST
def login_resend(request):
    return _resend(request, "login")


@login_required
@require_POST
def settings_resend(request):
    return _resend(request, "disable" if request.user.two_factor_enabled else "enable")
