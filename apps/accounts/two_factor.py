"""Email second factor with atomic verification and a per-account mail cooldown."""

import math
import uuid
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from .mail import send_site_mail
from .models import TwoFactorChallenge, User
from .verification import CODE_TTL, MAX_ATTEMPTS, RESEND_INTERVAL, EmailCode

SESSION_KEY = "pending_two_factor"
TITLES = {
    "enable": "Подключение двухфакторной аутентификации",
    "disable": "Отключение двухфакторной аутентификации",
    "login": "Подтверждение входа",
}


class CodeWait(Exception):
    def __init__(self, seconds):
        self.seconds = seconds
        super().__init__(f"Новый код можно запросить через {seconds} сек.")


def hash_code(challenge, code):
    return salted_hmac(
        "accounts.two_factor", f"{challenge.token}:{challenge.purpose}:{challenge.email}:{code}",
        algorithm="sha256",
    ).hexdigest()


def resend_wait(challenge):
    return max(0, math.ceil((challenge.sent_at + timedelta(seconds=RESEND_INTERVAL) - timezone.now()).total_seconds()))


def start(request, user, purpose, next_url="", backend="django.contrib.auth.backends.ModelBackend", resend=False):
    # Lock the user first in both start and verify; no concurrent sends/reset of attempts.
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user.pk)
        challenge = TwoFactorChallenge.objects.filter(user=user).first()
        if challenge and resend_wait(challenge):
            if (not resend and not challenge.consumed and challenge.purpose == purpose
                    and challenge.email == user.email and challenge.auth_hash == user.get_session_auth_hash()):
                request.session[SESSION_KEY] = {"token": str(challenge.token), "purpose": purpose,
                                            "next": next_url, "backend": backend}
                return challenge
            raise CodeWait(resend_wait(challenge))
        now = timezone.now()
        if challenge is None:
            challenge = TwoFactorChallenge(user=user)
        challenge.token = uuid.uuid4()
        challenge.purpose = purpose
        challenge.email = user.email
        challenge.auth_hash = user.get_session_auth_hash()
        challenge.sent_at = now
        challenge.expires_at = now + timedelta(seconds=CODE_TTL)
        challenge.attempts = 0
        challenge.consumed = False
        code = EmailCode._new_code()
        challenge.code_hash = hash_code(challenge, code)
        challenge.save()
    try:
        send_site_mail(
            f"{TITLES[purpose]}: {code}", "accounts/emails/two_factor_code",
            {"code": code, "minutes": CODE_TTL // 60, "heading": TITLES[purpose], "purpose": purpose}, user.email,
        )
    except Exception:
        TwoFactorChallenge.objects.filter(pk=challenge.pk, token=challenge.token).update(consumed=True)
        request.session.pop(SESSION_KEY, None)
        raise
    request.session[SESSION_KEY] = {"token": str(challenge.token), "purpose": purpose,
                                "next": next_url, "backend": backend}
    return challenge


def pending(request, purpose):
    data = request.session.get(SESSION_KEY, {})
    if data.get("purpose") != purpose:
        return None
    try:
        token = uuid.UUID(data.get("token", ""))
    except (ValueError, TypeError, AttributeError):
        return None
    challenge = TwoFactorChallenge.objects.select_related("user").filter(token=token, consumed=False).first()
    if not challenge:
        return None
    user = challenge.user
    if (not user.is_active or user.email != challenge.email
            or not constant_time_compare(user.get_session_auth_hash(), challenge.auth_hash)):
        return None
    if purpose in ("enable", "disable") and (not request.user.is_authenticated or request.user.pk != user.pk):
        return None
    if purpose == "login" and not user.two_factor_enabled:
        return None
    return challenge


def verify(request, purpose, code):
    challenge = pending(request, purpose)
    if challenge is None:
        return None, "Время вышло. Начните заново."
    with transaction.atomic():
        user = User.objects.select_for_update().filter(pk=challenge.user_id).first()
        if user is None:
            return None, "Код больше не действует. Начните заново."
        challenge = TwoFactorChallenge.objects.get(user=user)
        # Recheck token and account credentials under the same lock as start().
        if (str(challenge.token) != request.session[SESSION_KEY]["token"] or challenge.consumed
                or user.email != challenge.email or not user.is_active
                or not constant_time_compare(user.get_session_auth_hash(), challenge.auth_hash)):
            return None, "Код больше не действует. Начните заново."
        if timezone.now() >= challenge.expires_at:
            return None, "Код устарел. Отправьте новый."
        if challenge.attempts >= MAX_ATTEMPTS:
            return None, "Слишком много попыток. Отправьте новый код."
        if not constant_time_compare(challenge.code_hash, hash_code(challenge, code)):
            challenge.attempts += 1
            challenge.save(update_fields=["attempts"])
            left = MAX_ATTEMPTS - challenge.attempts
            return None, f"Неверный код. Осталось попыток: {left}." if left else "Слишком много попыток. Отправьте новый код."
        challenge.consumed = True
        challenge.save(update_fields=["consumed"])
        if purpose in ("enable", "disable"):
            user.two_factor_enabled = purpose == "enable"
            user.two_factor_version += 1
            user.save(update_fields=["two_factor_enabled", "two_factor_version"])
        return user, ""
