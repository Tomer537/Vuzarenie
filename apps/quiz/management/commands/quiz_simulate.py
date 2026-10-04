"""Симуляция теста на виртуальных школьниках (план адаптивного теста, 12.2).

    python manage.py quiz_simulate --runs 500 --seed 1
    python manage.py quiz_simulate --runs 200 --persona one_type flat

Берёт настоящий банк из базы. Печатает по каждому персонажу: процент по каждой цели (✓ / ✗),
доли clear / mixed / unclear, среднюю и максимальную длину; в конце — сводку и EST2 / EST3.
"""
from django.core.management.base import BaseCommand

from apps.quiz import config
from apps.quiz.bank import load_bank
from apps.quiz.simulate import LENGTH_MEAN, PERSONAS, simulate, summary


def pct(x):
    return f"{round(x * 100)}%"


class Command(BaseCommand):
    help = "Прогнать виртуальных школьников через тест и проверить цели симуляции"

    def add_arguments(self, parser):
        parser.add_argument("--runs", type=int, default=500)
        parser.add_argument("--seed", type=int, default=1)
        parser.add_argument("--persona", nargs="*", choices=[key for key, *_ in PERSONAS],
                            help="только эти персонажи")

    def handle(self, *args, **options):
        rows = simulate(load_bank(), runs=options["runs"], seed=options["seed"], only=options["persona"])
        failed = 0
        for row in rows:
            conf = " / ".join(pct(row.confidence[c]) for c in ("clear", "mixed", "unclear"))
            self.stdout.write(
                f"\n{row.name}  ·  clear / mixed / unclear: {conf}  ·  "
                f"длина {sum(row.lengths) / len(row.lengths):.1f}, макс {max(row.lengths)}"
            )
            for goal, share, threshold, sign, ok in row.goals:
                failed += not ok
                mark = self.style.SUCCESS("✓") if ok else self.style.ERROR("✗")
                self.stdout.write(f"  {mark} {goal:<32} {pct(share):>5}  (цель {sign} {pct(threshold)})")

        total = summary(rows)
        length_ok = LENGTH_MEAN[0] <= total["mean"] <= LENGTH_MEAN[1] and total["max"] <= config.MAX_LENGTH
        failed += not length_ok
        mark = self.style.SUCCESS("✓") if length_ok else self.style.ERROR("✗")
        self.stdout.write(
            f"\nВсе вместе: {mark} средняя длина {total['mean']:.1f} (цель {LENGTH_MEAN[0]}–{LENGTH_MEAN[1]}), "
            f"мин {total['min']}, макс {total['max']} (цель ≤ {config.MAX_LENGTH})"
        )
        self.stdout.write(
            f"Этап 2 в среднем {total['est2']:.1f} (EST2 = {config.EST2}), "
            f"этап 3 — {total['est3']:.1f} (EST3 = {config.EST3})"
        )
        if failed:
            self.stdout.write(self.style.ERROR(f"Не выполнено целей: {failed}"))
        else:
            self.stdout.write(self.style.SUCCESS("Все цели выполнены"))
