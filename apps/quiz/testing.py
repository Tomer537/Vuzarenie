"""Помощники для тестов других приложений: результат теста без прохождения."""
from .models import QuizResult

TYPES = ("realistic", "investigative", "artistic", "social", "enterprising", "conventional")


def quiz_result_data(top_types, top_areas, confidence="clear", **fields):
    """Поля результата нового теста (версия 2), как их сохраняет services.finish.

    Проценты: сильные типы 80, 75, 70, остальные 50. При unclear сильных типов и областей нет.
    """
    unclear = confidence == "unclear"
    scores = dict.fromkeys(TYPES, 50)
    scores.update({t: 80 - 5 * i for i, t in enumerate(top_types)})
    data = {
        "version": 2, "scores": scores, "area_scores": {a: 70 for a in top_areas},
        "top_types": [] if unclear else list(top_types),
        "top_areas": [] if unclear else list(top_areas),
        "consistency": 0.9, "confidence": confidence, "reason": "flat" if unclear else "",
        "questions_count": 24, "seed": 1, "answers": [],
    }
    data.update(fields)
    return data


def make_quiz_result(user, top_types, top_areas, confidence="clear", **fields):
    """Результат нового теста (версия 2) сразу в базе — без прохождения и без «Моих интересов»."""
    return QuizResult.objects.create(user=user, **quiz_result_data(top_types, top_areas, confidence, **fields))


def finish_quiz(client, top_types, top_areas, confidence="clear", user=None):
    """Как будто человек прошёл тест на сайте (services.finish): результат и «Мои интересы» по нему.

    user — вошедший пользователь (результат в базу); None — гость (результат в сессию клиента).
    """
    from apps.recs.interests import take_quiz
    from apps.recs.store import SessionStore, UserStore

    from .services import RESULT_KEY

    if user is not None:
        result = make_quiz_result(user, top_types, top_areas, confidence)
        take_quiz(UserStore(user), result)
        return result
    session = client.session
    data = quiz_result_data(top_types, top_areas, confidence)
    session[RESULT_KEY] = data
    result = QuizResult(**data)
    take_quiz(SessionStore(session), result)
    session.save()
    return result
