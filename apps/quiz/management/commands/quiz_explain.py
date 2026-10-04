"""Почему тест так решил: проигрывает ответы результата по шагам (план адаптивного теста, 10.3).

    python manage.py quiz_explain gleb@example.com   # последний результат версии 2
    python manage.py quiz_explain 42                 # результат по id

На каждом шаге: этап, пара (тип или область и текст занятия), ответ, счета после ответа, сильные типы.
В конце — результат и причина уверенности. Банк берётся вместе с выключенными занятиями,
чтобы ответы проигрались так же, как при прохождении.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.quiz.bank import load_bank
from apps.quiz.engine import A, B, CHECK, CONTROL, replay
from apps.quiz.models import QuizItem, QuizResult

KIND = {"pair": "пара", CONTROL: "контрольная", CHECK: "проверочная"}
CHOICE = {A: "A", B: "B", "none": "Не могу выбрать"}


def scores_line(scores, keys=None):
    keys = keys or sorted(scores, key=lambda k: -scores[k])
    return " · ".join(f"{k} {round(scores[k] * 100)}" for k in keys)


class Command(BaseCommand):
    help = "Показать по шагам, как тест пришёл к результату"

    def add_arguments(self, parser):
        parser.add_argument("who", help="email пользователя или id результата")

    def handle(self, *args, **options):
        result = self.find(options["who"])
        bank = load_bank(include_inactive=True)
        texts = dict(QuizItem.objects.values_list("id", "text"))
        answers = result.answers
        out = self.stdout.write
        out(f"Результат #{result.pk} · {result.user} · {result.created_at:%d.%m.%Y %H:%M} · seed {result.seed}")

        for i, answer in enumerate(answers):
            before = replay(bank, result.seed, answers[:i])
            after = replay(bank, result.seed, answers[:i + 1])
            a, b = bank.items.get(answer["a"]), bank.items.get(answer["b"])
            out(f"\n{i + 1:>2}. Этап {before.stage} · {KIND.get(answer['kind'], answer['kind'])}")
            for side, item, item_id in (("A", a, answer["a"]), ("B", b, answer["b"])):
                label = (item.area_code or item.type_code) if item else "удалено"
                out(f"    {side} [{label}] {texts.get(item_id, '—')}")
            ms = answer.get("ms")
            out(f"    Ответ: {CHOICE.get(answer['choice'], answer['choice'])}"
                + (f" ({ms / 1000:.1f} с)" if ms is not None else ""))
            if a is None or b is None:
                out("    Занятия нет в банке — ответ пропущен")
                continue
            if answer["kind"] == CHECK:
                out("    В счёт не идёт: проверяет, совпадает ли выбор с прошлым")
                continue
            out(f"    Типы: {scores_line(after.type_scores)}")
            if a.area_code and b.area_code and before.stage == 3:
                out(f"    Области: {scores_line(after.area_scores, [a.area_code, b.area_code])}")
            out(f"    Сильные: {', '.join(after.strong_types) or 'нет'}")

        final = replay(bank, result.seed, answers)
        if final.result is None:
            out(self.style.WARNING("\nПрохождение не закончено — результата нет"))
            return
        r = final.result
        out(f"\nУверенность: {r.confidence}{f' ({r.reason})' if r.reason else ''}")
        out(f"  согласованность {r.consistency}, противоречий {r.contradictions}, "
            f"«Не могу выбрать» {round(r.none_share * 100)}%, медиана {r.median_ms} мс")
        out(f"Сильные типы: {', '.join(r.top_types) or 'нет'}")
        out(f"Подходящие области: {', '.join(r.top_areas) or 'нет'}")
        if (r.top_types, r.top_areas, r.confidence) != (result.top_types, result.top_areas, result.confidence):
            out(self.style.WARNING(
                f"Сохранено другое: {result.top_types}, {result.top_areas}, {result.confidence} — "
                "банк или config менялись после прохождения"
            ))

    def find(self, who):
        if who.isdigit():
            result = QuizResult.objects.filter(pk=int(who)).first()
        else:
            user = get_user_model().objects.filter(email__iexact=who).first()
            if user is None:
                raise CommandError(f"Пользователь {who} не найден")
            result = user.quiz_results.filter(version=2).first()
        if result is None or result.version != 2 or result.seed is None:
            raise CommandError("Результата нового теста (версия 2) нет")
        return result
