"""Synthetic regression cases for the historical evaluation workflow."""

from datetime import date, timedelta
from pathlib import Path
import random
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backtest_penaltyblog as bt


DAY = date(2024, 9, 1)


def match(match_id, day, home="A", away="B", season="2024-25", hg=2, ag=1):
    result = "H" if hg > ag else "D" if hg == ag else "A"
    return bt.Match(match_id, season, day, day.strftime("%d/%m/%Y"), "15:00",
                    home, away, hg, ag, result)


def history():
    return [match(str(i), DAY - timedelta(days=i + 1), season="2023-24") for i in range(200)]


class BacktestTests(unittest.TestCase):
    def test_window_excludes_every_same_day_fixture_and_future(self):
        rows = history() + [
            match("boundary", DAY - timedelta(days=1095), season="2021-22"),
            match("too_old", DAY - timedelta(days=1096), season="2021-22"),
            match("same_early", DAY),
            match("same_late", DAY),
            match("future", DAY + timedelta(days=1)),
        ]
        first, next_day = bt.schedule(rows, "2024-25")
        ids = {m.match_id for m in first.history}
        self.assertEqual(len(ids), 201)
        self.assertIn("boundary", ids)
        self.assertTrue({"too_old", "same_early", "same_late", "future"}.isdisjoint(ids))
        self.assertEqual({m.match_id for m in first.fixtures}, {"same_early", "same_late"})
        self.assertIn("same_early", {m.match_id for m in next_day.history})
        self.assertEqual(bt.day_audit(first)["training_cutoff_exclusive"], str(DAY))

    def test_partly_excluded_day_keeps_eligible_fixture_and_correct_counts(self):
        rows = history() + [match("valid", DAY), match("new", DAY, home="New"),
                            match("new_again", DAY, away="New")]
        days = bt.schedule(rows, "2024-25")
        self.assertEqual([m.match_id for m in days[0].fixtures], ["valid"])
        self.assertEqual([row["match_id"] for row in days[0].excluded], ["new", "new_again"])
        self.assertEqual(days[0].excluded[0]["home_appearances"], 0)
        self.assertEqual(set(bt.baselines(days)["rolling_frequency"]), {"valid"})

    def test_probability_and_market_validation(self):
        for values in [(0.2, 0.3, 0.4), (float("nan"), 0, 1), (-0.1, 0.1, 1)]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                bt.validated_probabilities(values)
        names = ("H", "D", "A")
        self.assertIsNone(bt.market_probabilities({"H": "2.0", "D": "3.0"}, names))
        self.assertEqual(bt.market_probabilities(dict.fromkeys(names, "3.0"), names), (1 / 3,) * 3)

    def test_metrics_on_known_probabilities(self):
        sample = match("fixture", DAY)
        stats = bt.score([sample], {"fixture": (0.5, 0.25, 0.25)})
        self.assertEqual(stats["accuracy"], 1)
        self.assertAlmostEqual(stats["log_loss"], 0.6931471805599453)
        self.assertEqual(stats["brier"], 0.375)
        self.assertEqual(stats["calibration"]["H"]["ece"], 0.5)
        self.assertEqual(bt.score([sample], {}), {"predictions": 0})

    def test_day_is_fitted_once_and_failure_has_reason(self):
        days = bt.schedule(history() + [match("a", DAY), match("b", DAY)], "2024-25")

        class Model:
            fits = 0

            def __init__(self, *args, weights):
                self.training_count = len(weights)

            def fit(self):
                Model.fits += 1
                if self.training_count != 200:
                    raise RuntimeError("invalid training count")

            def predict(self, home, away):
                return SimpleNamespace(home_draw_away=(0.5, 0.25, 0.25))

        def weights(dates, xi, base_date):
            self.assertTrue(all(d < base_date for d in dates))
            return [1] * len(dates)

        predictions, failures = bt.fit_and_predict(days, Model, weights, 0)
        self.assertEqual(Model.fits, 1)
        self.assertEqual(set(predictions), {"a", "b"})
        self.assertEqual(failures, [])
        predictions, failures = bt.fit_and_predict(days, Model, lambda *a, **kw: [], 0)
        self.assertEqual(predictions, {})
        self.assertEqual(failures[0]["affected_matches"], 2)
        self.assertIn("invalid training count", failures[0]["reason"])

    def test_validation_only_selection_then_single_xi_per_test_model(self):
        validation = match("validation", DAY)
        test = match("test", DAY + timedelta(days=370), season="2025-26")
        calls = []

        def predict(days, model, _, xi):
            eligible = [fixture for day in days for fixture in day.fixtures]
            calls.append((eligible[0].season, model.__name__, xi))
            p = (0.8, 0.1, 0.1) if xi == 0.00190 else (0.6, 0.2, 0.2)
            return {m.match_id: p for m in eligible}, []

        with patch.object(bt, "fit_and_predict", side_effect=predict):
            report, _, _, search = bt.backtest(history() + [validation, test], audit_only=False)
        self.assertEqual(report["selected_xi"], dict.fromkeys(bt.MODEL_NAMES, 0.00190))
        self.assertEqual(len(calls), len(bt.MODEL_NAMES) * (len(bt.XI_GRID) + 1))
        self.assertEqual(calls[-3:], [("2025-26", name, 0.00190) for name in bt.MODEL_NAMES])
        self.assertTrue(all(season == "2024-25" for season, _, _ in calls[:-3]))
        self.assertEqual(len(search), 3)

    def test_actual_penaltyblog_api_on_synthetic_data(self):
        from penaltyblog import models

        rng = random.Random(421)
        pairings = [(a, b) for a in "ABCD" for b in "ABCD" if a != b]
        rows = [match(str(i), DAY - timedelta(days=i + 1), *pairings[i % 12],
                      season="2023-24", hg=rng.randrange(4), ag=rng.randrange(4))
                for i in range(240)]
        days = bt.schedule(rows + [match("fixture", DAY)], "2024-25")
        for name in bt.MODEL_NAMES:
            with self.subTest(model=name):
                predictions, failures = bt.fit_and_predict(days, getattr(models, name),
                                                          models.dixon_coles_weights, 0.00190)
                self.assertEqual(failures, [])
                self.assertEqual(set(predictions), {"fixture"})
                self.assertAlmostEqual(sum(predictions["fixture"]), 1)


if __name__ == "__main__":
    unittest.main()
