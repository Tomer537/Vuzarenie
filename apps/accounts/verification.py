"""Коды подтверждения на почту: регистрация и «Забыли пароль».

Обе вещи устроены одинаково, поэтому логика общая (класс EmailCode),
а внизу файла два готовых объекта: registration и password_reset.

Регистрация:
1. Человек заполняет форму. Аккаунт ещё НЕ создаём: кладём email, имя и хеш
   пароля в сессию вместе с хешем кода и отправляем код письмом.
2. На странице /register/confirm/ он вводит 6 цифр из письма.
3. Код совпал — создаём пользователя и сразу входим.
   (Так в базе не копятся неподтверждённые аккаунты, и чужой человек
   не может «занять» вашу почту, просто начав регистрацию.)

Смена почты (в настройках профиля): код уходит на НОВУЮ почту —
так мы проверяем, что она правда ваша. Пока код не введён, почта старая.

Сброс пароля:
1. Человек вводит почту на /password/reset/.
2. Если такой аккаунт есть — шлём код. Если нет — письмо НЕ шлём, но страница
   выглядит точно так же. Иначе через эту форму можно было бы проверять,
   зарегистрирован ли чужой email.
3. На /password/reset/confirm/ вводит код и новый пароль.
"""

import math
import secrets
import time

from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils.crypto import constant_time_compare, salted_hmac

CODE_LENGTH = 6
CODE_TTL = 10 * 60        # код живёт 10 минут
MAX_ATTEMPTS = 5          # столько раз можно ошибиться, потом нужен новый код
RESEND_INTERVAL = 60      # новый код — не чаще раза в минуту


def mask_email(email):
    """da***@mail.ru — чтобы показать, куда ушёл код, не светя почту целиком."""
    local, _, domain = email.partition("@")
    return f"{local[:2]}***@{domain}"


class EmailCode:
    """Один «сценарий с кодом»: где хранить в сессии, какое письмо слать."""

    def __init__(self, session_key, subject, template):
        self.session_key = session_key  # ключ в request.session
        self.subject = subject          # тема письма, {code} подставится
        self.template = template        # текст письма

    def _hash_code(self, email, code):
        """Храним в сессии не сам код, а его хеш (HMAC с SECRET_KEY сайта).

        Сессии лежат в базе: даже если кто-то увидит таблицу сессий, по хешу
        код не узнать. session_key в «соли» — чтобы код регистрации
        не подошёл для сброса пароля и наоборот.
        """
        return salted_hmac(f"accounts.{self.session_key}", f"{email}:{code}").hexdigest()

    @staticmethod
    def _new_code():
        """Случайные 6 цифр. secrets — криптостойкий генератор, random для этого не годится."""
        return f"{secrets.randbelow(10 ** CODE_LENGTH):0{CODE_LENGTH}d}"

    def start(self, request, email, silent=False, **data):
        """Запомнить данные в сессии и отправить код.

        silent=True — письмо не отправляем (для сброса пароля, если аккаунта нет).
        data — что ещё нужно запомнить до ввода кода (имя, хеш пароля, next).
        """
        request.session[self.session_key] = {"email": email, "silent": silent, **data}
        self.send_new_code(request)

    def get(self, request):
        """Данные незавершённого сценария или None."""
        return request.session.get(self.session_key)

    def send_new_code(self, request):
        """Создать новый код, сбросить счётчик ошибок и отправить письмо."""
        pending = request.session[self.session_key]
        code = self._new_code()
        now = time.time()
        pending.update({
            "code_hash": self._hash_code(pending["email"], code),
            "expires_at": now + CODE_TTL,
            "sent_at": now,
            "attempts": 0,
        })
        # Меняем вложенный словарь — Django сам этого не заметит, говорим явно
        request.session.modified = True
        if not pending["silent"]:
            send_mail(
                subject=self.subject.format(code=code),
                message=render_to_string(self.template, {"code": code, "minutes": CODE_TTL // 60}),
                from_email=None,  # None = DEFAULT_FROM_EMAIL из настроек
                recipient_list=[pending["email"]],
            )

    def resend_wait(self, request):
        """Сколько секунд ждать до повторной отправки (0 — можно сейчас)."""
        pending = self.get(request)
        if not pending:
            return 0
        return max(0, math.ceil(pending["sent_at"] + RESEND_INTERVAL - time.time()))

    def check(self, request, code):
        """Проверить введённый код. Возвращает (успех, текст ошибки)."""
        pending = self.get(request)
        if not pending:
            return False, "Время вышло. Начните заново."
        if time.time() > pending["expires_at"]:
            return False, "Код устарел. Отправьте новый."
        if pending["attempts"] >= MAX_ATTEMPTS:
            return False, "Слишком много попыток. Отправьте новый код."

        # constant_time_compare сравнивает за одинаковое время, чтобы по скорости
        # ответа нельзя было угадывать код по символам
        if constant_time_compare(pending["code_hash"], self._hash_code(pending["email"], code)):
            return True, ""

        pending["attempts"] += 1
        request.session.modified = True
        left = MAX_ATTEMPTS - pending["attempts"]
        if left == 0:
            return False, "Слишком много попыток. Отправьте новый код."
        return False, f"Неверный код. Осталось попыток: {left}."

    def finish(self, request):
        """Убрать данные из сессии и вернуть их."""
        return request.session.pop(self.session_key, None)


registration = EmailCode(
    "pending_registration",
    subject="Код подтверждения: {code}",
    template="accounts/emails/register_code.txt",
)

password_reset = EmailCode(
    "pending_password_reset",
    subject="Код для сброса пароля: {code}",
    template="accounts/emails/password_reset_code.txt",
)

email_change = EmailCode(
    "pending_email_change",
    subject="Код для смены почты: {code}",
    template="accounts/emails/email_change_code.txt",
)
