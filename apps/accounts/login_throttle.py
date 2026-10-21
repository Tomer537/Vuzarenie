"""Shared, atomic login budget. Never trust client-supplied forwarding headers."""

import ipaddress
import logging
import secrets
from functools import lru_cache

import redis
from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.shortcuts import render
from django.utils.crypto import salted_hmac

from apps.scores.services import cached_latest_year

logger = logging.getLogger(__name__)
LIMIT = 15
WINDOW = 30 * 60
LEASE = 60  # abandoned requests release their slots automatically

# Reserve before password hashing. Pending requests share the same 15-slot budget,
# so simultaneous requests cannot race past the limit.
RESERVE = """
local state, pending = KEYS[1], KEYS[2]
local now = tonumber(redis.call('TIME')[1])
if redis.call('HGET', state, 'blocked') == '1' then
    return math.max(1, redis.call('TTL', state))
end
redis.call('ZREMRANGEBYSCORE', pending, '-inf', now)
local failures = tonumber(redis.call('HGET', state, 'failures') or '0')
if failures + redis.call('ZCARD', pending) >= tonumber(ARGV[2]) then
    return 1
end
redis.call('ZADD', pending, now + tonumber(ARGV[3]), ARGV[1])
redis.call('EXPIRE', pending, ARGV[3])
return 0
"""

FINISH = """
local state, pending = KEYS[1], KEYS[2]
local deadline = tonumber(redis.call('ZSCORE', pending, ARGV[1]) or '0')
local now = tonumber(redis.call('TIME')[1])
if redis.call('ZREM', pending, ARGV[1]) == 0 then return 0 end
if deadline <= now then return 0 end
if redis.call('HGET', state, 'blocked') == '1' then return 1 end
if ARGV[2] == '1' then
    redis.call('HSET', state, 'failures', 0)
else
    local failures = redis.call('HINCRBY', state, 'failures', 1)
    if failures >= tonumber(ARGV[3]) then
        redis.call('HSET', state, 'blocked', 1)
    end
end
redis.call('EXPIRE', state, ARGV[4])
return 1
"""


@lru_cache(maxsize=4)
def redis_client(url):
    return redis.Redis.from_url(
        url, socket_connect_timeout=0.3, socket_timeout=0.3,
        max_connections=32,
    )


def client_key(request):
    # Caddy overwrites this dedicated header; Docker does not expose Django's port.
    # For runserver/direct deployments use the actual socket peer instead.
    address = request.META.get(
        "HTTP_X_LOGIN_CLIENT_IP" if settings.LOGIN_TRUST_PROXY else "REMOTE_ADDR", ""
    )
    try:
        ip = ipaddress.ip_address(address)
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
    except ValueError:
        return None
    digest = salted_hmac("login-ip", str(ip), algorithm="sha256").hexdigest()
    return f"login-throttle:{{{digest}}}"


@receiver(user_logged_in, dispatch_uid="login_throttle_success")
def login_succeeded(sender, request, **kwargs):
    if request is not None:
        request._login_throttle_success = True


def refused(request, heading, text, status, retry_after):
    """Отказ входа страницей на бумаге (docs/redesign-v5/PROMPT.md, 6.9; accounts/login_refused.html). Без запросов
    к базе — год в подвале только из кэша, пароль не проверяется. Код и заголовки ответа — как у прежнего текста."""
    response = render(
        request, "accounts/login_refused.html",
        {"heading": heading, "text": text, "footer_year": cached_latest_year}, status=status,
    )
    response["Retry-After"] = str(retry_after)
    response["Cache-Control"] = "no-store"
    return response


def unavailable(request):
    """503: защита не может проверить попытки (Redis недоступен) — вход закрыт."""
    return refused(request, "Вход временно недоступен", "Попробуйте через минуту.", 503, 60)


def too_many(request, wait):
    """429: слишком много попыток с этого адреса; wait — секунд до следующей попытки."""
    minutes = (wait + 59) // 60
    return refused(request, "Слишком много попыток входа", f"Попробуйте через {minutes} мин.", 429, wait)


class LoginThrottleMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        reservation = getattr(request, "_login_throttle_reservation", None)
        if reservation:
            client, keys, token = reservation
            try:
                finished = client.eval(
                    FINISH, 2, *keys, token,
                    int(getattr(request, "_login_throttle_success", False)), LIMIT, WINDOW,
                )
                if not finished:
                    logger.warning("Login throttle reservation expired before completion")
                    return unavailable(request)
            except redis.RedisError as error:
                # The reservation still consumes a slot until its short lease expires.
                logger.warning("Could not finish login throttle reservation (%s)", type(error).__name__)
                # Never return an unaccounted successful login cookie to the client.
                return unavailable(request)
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = request.resolver_match
        if request.method != "POST" or match.url_name not in (
            "login", "login_two_factor", "login_two_factor_resend",
        ):
            return None
        # Authenticated 2FA settings use the account's atomic challenge budget
        # and mail cooldown. They must not depend on the login IP/Redis gateway.
        if match.namespace not in ("", "admin"):
            return None
        key = client_key(request)
        if key is None:
            logger.warning("Login throttle missing or invalid client IP (trusted_proxy=%s)", settings.LOGIN_TRUST_PROXY)
            return unavailable(request)
        client = redis_client(settings.LOGIN_REDIS_URL)
        keys = (key, key + ":pending")
        token = secrets.token_hex(16)
        try:
            wait = client.eval(RESERVE, 2, *keys, token, LIMIT, LEASE)
        except redis.RedisError as error:
            logger.warning("Login throttle Redis unavailable; refusing login (%s)", type(error).__name__)
            return unavailable(request)
        if wait:
            return too_many(request, wait)
        request._login_throttle_reservation = (client, keys, token)
        return None
