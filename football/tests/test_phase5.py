"""Synthetic checks for fixture reconciliation and feature-time isolation."""

from datetime import date, timedelta
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_phase4_samples import reconcile
from backtest_penaltyblog import Match
from backtest_phase5_features import Correction, fit, predict, prior_training, realize
from prematch_features import build_features


DAY = date(2024, 9, 1)


def fixture(match_id, day, home="A", away="B", hg=2, ag=1):
    return Match(match_id, "2024-25", day, day.isoformat(), "", home, away, hg, ag,
                 "H" if hg > ag else "D" if hg == ag else "A")


class FeatureTests(unittest.TestCase):
    def test_form_and_schedule_do_not_use_target_same_day_or_future(self):
        past = [fixture(str(i), DAY - timedelta(days=i+1), *("AB" if i % 2 else "BA"),
                        hg=i % 3, ag=1) for i in range(12)]
        target = fixture("target", DAY)
        for group in ("A", "C"):
            with self.subTest(group=group):
                first, audited = build_features(past + [target], {"target"}, group)
                changed = fixture("target", DAY, hg=9, ag=0)
                second, cutoff = build_features(past + [changed, fixture("extra", DAY, hg=0, ag=9),
                                                        fixture("future", DAY + timedelta(days=1))],
                                                {"target"}, group)
                self.assertEqual(first, second)
                self.assertEqual(audited, cutoff)
                self.assertEqual(cutoff["target"], DAY - timedelta(days=1))

    def test_history_slice_keeps_lower_bound_but_excludes_prediction_date(self):
        dates = [DAY - timedelta(days=d) for d in (1096, 1095, 1, 0, -1)]
        rows = [fixture(str(i), day) for i, day in enumerate(dates)]
        self.assertEqual([m.match_id for m in prior_training(rows, DAY)], ["1", "2"])

    def test_zero_coefficients_preserve_fixed_baseline(self):
        correction = Correction(np.zeros(1), np.ones(1), np.zeros((1, 2)))
        raw = [[.2, .3, .5], [.5, .3, .2]]
        np.testing.assert_allclose(predict(correction, [[-10], [15]], raw), raw, rtol=0, atol=1e-14)

    def test_transform_needs_no_test_outcome_and_returns_valid_probabilities(self):
        labels = np.array([0, 0, 2, 2, 1, 1] * 5)
        features = [[1], [2], [-1], [-2], [0], [.1]] * 5
        raw = [[.36, .29, .35]] * len(features)
        correction = fit(features, raw, labels, .01)
        target = fixture("t", DAY)
        revised = fixture("t", DAY, hg=0, ag=5)
        x, p = {"t": [1.5]}, {"t": (.36, .29, .35)}
        a = realize(correction, [target], x, p)
        b = realize(correction, [revised], x, p)
        self.assertEqual(a, b)
        self.assertAlmostEqual(sum(a["t"]), 1)
        self.assertGreater(a["t"][0], p["t"][0])

    def test_reconciliation_identifies_coverage_delta_with_unchanged_match(self):
        target = fixture("target", DAY, "new", "old")
        original = [target] + [fixture(f"o{i}", DAY - timedelta(days=i+1), "old", "other") for i in range(12)]
        original.extend(fixture(f"historical-{i}", DAY - timedelta(days=i+13), "A", "B") for i in range(200))
        added_history = [fixture(f"a{i}", DAY - timedelta(days=200+i), "new", "other") for i in range(10)]
        report = reconcile({"2024-25": set()}, {}, {"2024-25": {"target"}}, original, original + added_history)
        self.assertEqual(report["delta_added"][0]["original_history"]["home"], 0)
        self.assertEqual(report["delta_added"][0]["expanded_history"]["home"], 10)
        self.assertEqual(report["delta_removed"], [])
        self.assertFalse(report["metrics_pooled"])


if __name__ == "__main__":
    unittest.main()
