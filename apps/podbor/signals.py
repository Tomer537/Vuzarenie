from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from .services import EXAMS_SESSION_KEY, save_user_exams


@receiver(user_logged_in)
def save_guest_exams(sender, request, user, **kwargs):
    """Гость ввёл баллы ЕГЭ, потом вошёл или зарегистрировался: сохраняем их в профиль.

    Баллы из сессии свежее, поэтому они заменяют то, что было в профиле.
    """
    exams = request.session.pop(EXAMS_SESSION_KEY, None)
    if exams and exams.get("scores"):
        save_user_exams(user, exams["scores"], exams.get("bonus", 0), exams.get("is_estimate", True))
