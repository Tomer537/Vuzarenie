"""Почему сайт советует человеку именно это (план, 10.6) — вместо истории изменений.

    python manage.py recs_explain 575Thomas575@gmail.com

Печатает: тест и сильные типы; 16 областей с весом и разбором, откуда он взялся;
топ-10 программ со счётом; топ-5 вузов; перспективное направление. Ничего не меняет.
Главный инструмент калибровки чисел в weights.py (план, раздел 13).
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.catalog.models import University
from apps.quiz import services as quiz_services
from apps.recs.profile import profile_for_user
from apps.recs.scoring import (
    chance_factor, diversify, evaluate_programs, passing_per_exam, perspective, rank_universities, reasons_for,
)

PLACES = {"any": "бюджет и платное", "budget": "только бюджет", "paid": "только платное"}


def breakdown(contributions):
    """«отмечено вами 1.00, программа в списке 3 × 0.30» — одинаковые вклады одной строкой."""
    counts = {}
    for label, value in contributions:
        counts[(label, value)] = counts.get((label, value), 0) + 1
    return ", ".join(
        f"{label} {n} × {value:.2f}" if n > 1 else f"{label} {value:.2f}" for (label, value), n in counts.items()
    ) or "—"


def cut(text, width):
    """Строка ровно width символов: длинная обрезается с «…»."""
    text = str(text)
    return text[:width - 1] + "…" if len(text) > width else text.ljust(width)


class Command(BaseCommand):
    help = "Показать профиль интересов и выдачу рекомендаций для пользователя"

    def add_arguments(self, parser):
        parser.add_argument("email", help="email пользователя")
        parser.add_argument("--top", type=int, default=10, help="сколько программ показать (по умолчанию 10)")

    def handle(self, *args, email, top, **options):
        user = get_user_model().objects.filter(email__iexact=email).first()
        if user is None:
            raise CommandError(f"Пользователь {email} не найден")
        profile = profile_for_user(user)
        items = evaluate_programs(profile)
        out = self.stdout.write

        self.section(f"Профиль: {user.email}")
        latest = quiz_services.latest_result(user)
        if latest:
            scores = ", ".join(f"{code} {value}" for code, value in sorted(latest.scores.items(), key=lambda x: -x[1]))
            out(f"Тест {latest.created_at:%d.%m.%Y %H:%M}: {scores}")
            out(f"Уверенность: {latest.confidence}{f' ({latest.reason})' if latest.reason else ''}")
            out(f"Сильные типы: {', '.join(profile.strong_types) or 'нет (тест не различает)'}")
            out(f"Подходящие области: {', '.join(latest.top_areas) or 'нет'}")
        else:
            out("Тест: не пройден")
        exams = profile.exams["scores"]
        out(f"Баллы ЕГЭ: {', '.join(f'{c} {v}' for c, v in exams.items()) if exams else 'не введены'}"
            + (f", достижения +{profile.exams['bonus']}" if profile.exams["bonus"] else ""))
        prefs = profile.prefs
        out(f"Предпочтения: {prefs['city'] or 'любой город'}, {PLACES[prefs['place']]}"
            + (f", не дороже {prefs['max_fee']} ₽" if prefs["max_fee"] else ""))
        out(f"В списке: {len(profile.saved_program_ids)}, лайков: {len(profile.liked_university_ids)}")
        out("Режим «все области»: " + ("да — интересы сняты, области равны; тест, список и лайки "
                                         "весов областям не дают" if profile.all_areas_mode else "нет"))
        out(f"Сигналы интереса: {'да' if profile.has_interest_signals else 'нет'}, "
            f"сигналы вообще (с баллами): {'да' if profile.has_signals else 'нет'}")

        self.section("Области")
        out(f"{cut('Область', 14)} {cut('Вес', 5)} {cut('Запись', 13)} {cut('Причины', 28)} Откуда вес (1 − Π(1 − вклад))")
        for area in sorted(profile.areas.values(), key=lambda a: (-a.weight, a.code)):
            record = f"{area.state} / {area.source}" if area.state else "—"
            reasons = "; ".join(area.reasons) or "—"
            out(f"{cut(area.code, 14)} {area.weight:5.2f} {cut(record, 13)} {cut(reasons, 28)} {breakdown(area.contributions)}")

        self.section(f"Топ-{top} программ (как в подборе: с разнообразием по вузам)")
        out(f"{cut('#', 3)} {cut('score', 5)} {cut('match', 5)} {cut('группа', 7)} {cut('×шанс', 5)} "
            f"{cut('запас', 5)} {cut('место', 6)} {cut('на экз', 6)} {cut('вуз', 11)} {cut('программа', 36)} причины")
        for n, item in enumerate(diversify(list(items))[:top], 1):
            university = item["university"].short_name or item["university"].name
            margin = f"{item['diff']:+d}" if item["diff"] is not None else "—"
            per_exam = passing_per_exam(item)
            per_exam = f"{per_exam:.1f}" if per_exam is not None else "—"
            place = {"budget": "бюджет", "paid": "платно"}.get((item["place"] or {}).get("place_type"), "—")
            out(f"{cut(n, 3)} {item['score']:5.2f} {item['match']:5.2f} {cut(item['group'], 7)} "
                f"{chance_factor(item, profile):5.2f} {cut(margin, 5)} {cut(place, 6)} {cut(per_exam, 6)} {cut(university, 11)} {cut(item['program'].name, 36)} "
                f"{'; '.join(reasons_for(item, profile))}")

        self.section("Топ-5 вузов (сумма трёх лучших программ)")
        universities = rank_universities(list(University.objects.all()), items, profile)
        for n, u in enumerate(universities[:5], 1):
            level = f"{u.recs_level:.1f}" if u.recs_level is not None else "—"
            out(f"{cut(n, 3)} {u.recs_score:5.2f}  {u.short_name or u.name}  "
                f"(уровень: {level} на испытание, с проходными: {u.recs_with_passing})")
        if not profile.has_signals:
            out("Сигналов нет: вузы по уровню (медиана проходного на испытание), потом по числу программ с проходными")

        self.section("Перспективное направление")
        result = perspective(items, profile)
        modes = {"look": "Стоит посмотреть", "confirm": "Уже в вашем списке",
                 "none": "Подходящих программ нет", "empty": "Пусто: нет сигналов интереса"}
        out(f"Режим: {result['mode']} — {modes[result['mode']]}")
        if result["item"]:
            item = result["item"]
            out(f"{result['direction']} — {item['program'].name} ({item['university'].short_name or item['university'].name}), "
                f"score {item['score']:.2f}")
            out(f"Причины: {'; '.join(result['reasons'])}")

    def section(self, title):
        self.stdout.write("")
        self.stdout.write(self.style.MIGRATE_HEADING(title))
