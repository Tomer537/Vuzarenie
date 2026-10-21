from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from .models import QuizResult
from .services import RESULT_FIELDS, RESULT_KEY, SESSION_KEY, latest_result


@receiver(user_logged_in)
def save_guest_result(sender, request, user, **kwargs):
    """Гость прошёл тест, потом вошёл или зарегистрировался: сохраняем результат в профиль.

    Сигнал user_logged_in отправляет сам Django при любом входе,
    в том числе при login() сразу после регистрации. Незаконченное прохождение (quiz_run)
    остаётся в сессии и продолжается уже от имени пользователя.
    Свежее заменяет прежнее, кроме одного случая: результат гостя без сильных типов (unclear) не ложится поверх
    ясного результата аккаунта — расчёт теста тот же, просто такой результат в профиль не переносим.
    """
    if request is None:
        return
    request.session.pop(SESSION_KEY, None)  # результат старого теста (версия 1) не переносим
    data = request.session.pop(RESULT_KEY, None)
    if not data or data.get("version") != 2:
        return
    unclear = QuizResult.Confidence.UNCLEAR
    if data.get("confidence") == unclear:
        latest = latest_result(user)
        if latest and latest.confidence != unclear:
            return
    QuizResult.objects.create(user=user, **{k: data[k] for k in RESULT_FIELDS if k in data})
