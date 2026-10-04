from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from .models import QuizResult
from .services import RESULT_FIELDS, RESULT_KEY, SESSION_KEY


@receiver(user_logged_in)
def save_guest_result(sender, request, user, **kwargs):
    """Гость прошёл тест, потом вошёл или зарегистрировался: сохраняем результат в профиль.

    Сигнал user_logged_in отправляет сам Django при любом входе,
    в том числе при login() сразу после регистрации. Незаконченное прохождение (quiz_run)
    остаётся в сессии и продолжается уже от имени пользователя.
    """
    if request is None:
        return
    request.session.pop(SESSION_KEY, None)  # результат старого теста (версия 1) не переносим
    data = request.session.pop(RESULT_KEY, None)
    if data and data.get("version") == 2:
        QuizResult.objects.create(user=user, **{k: data[k] for k in RESULT_FIELDS if k in data})
