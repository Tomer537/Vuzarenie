"""Главные цели симуляции (план адаптивного теста, 12.2) на настоящем банке и фиксированном seed.

Чтобы правка config или банка не испортила качество незаметно. Полная проверка — quiz_simulate
на 500 прогонов; здесь 100 прогонов и только главные персонажи, чтобы тест шёл секунды.
"""
from django.test import TestCase

from .. import config
from ..bank import load_bank
from ..simulate import LENGTH_MEAN, simulate, summary

MAIN = ["one_type", "two_types", "one_area", "coin_fast", "always_left"]


class SimulationTests(TestCase):
    fixtures = ["quiz", "quiz_items"]

    @classmethod
    def setUpTestData(cls):
        cls.rows = simulate(load_bank(), runs=100, seed=1, only=MAIN)

    def test_main_goals(self):
        for row in self.rows:
            for goal, share, threshold, sign, ok in row.goals:
                with self.subTest(persona=row.name, goal=goal):
                    self.assertTrue(ok, f"{round(share * 100)}%, цель {sign} {round(threshold * 100)}%")

    def test_length(self):
        total = summary(self.rows)
        self.assertGreaterEqual(total["min"], config.MIN_LENGTH)
        self.assertLessEqual(total["max"], config.MAX_LENGTH)
        self.assertTrue(LENGTH_MEAN[0] <= total["mean"] <= LENGTH_MEAN[1], total["mean"])
