"""Synthetic safeguards for chronological calibration and paired inference."""

from datetime import date, timedelta
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import audit_openfootball_current as current
import backtest_penaltyblog as pb
import backtest_rolling_origin as rolling


START = date(2024, 8, 1)


def fixture(i, day=START, result="H"):
    return pb.Match(str(i), "2024-25", day, day.isoformat(), "", "home", "away", 2, 1, result)


class RollingOriginTests(unittest.TestCase):
    def test_validation_cut_keeps_whole_dates(self):
        days = [SimpleNamespace(day=START + timedelta(days=i), fixtures=[None] * size)
                for i, size in enumerate([4, 4, 3, 3])]
        prefix, tail = rolling.split_validation(days)
        self.assertEqual(len(prefix), 2)
        self.assertEqual(sum(len(day.fixtures) for day in prefix), 8)
        self.assertLess(prefix[-1].day, tail[0].day)
        with self.assertRaises(ValueError):
            rolling.split_validation(days[:1])

    def test_temperature_identity_and_normalization(self):
        raw = (0.7, 0.2, 0.1)
        self.assertEqual(rolling.temperature_scale(raw, 1), raw)
        hotter = rolling.temperature_scale(raw, 2)
        self.assertAlmostEqual(sum(hotter), 1)
        self.assertLess(hotter[0], raw[0])
        self.assertGreater(rolling.temperature_scale(raw, 0.5)[0], raw[0])

    def test_temperature_ignores_matches_outside_calibration(self):
        calibration = [fixture(i, result=("H", "D", "A")[i % 3]) for i in range(24)]
        raw = {m.match_id: (0.9, 0.05, 0.05) for m in calibration}
        result = rolling.fit_temperature(calibration, raw)
        result_with_future = rolling.fit_temperature(calibration, {**raw, "future": (0.1, 0.2, 0.7)})
        self.assertEqual(result, result_with_future)
        self.assertEqual(result["matches"], 24)
        self.assertGreater(result["temperature"], 1)
        self.assertLess(result["calibration_log_loss_scaled"], result["calibration_log_loss_raw"])

    def test_test_transform_never_reoptimizes_temperature(self):
        temperatures = {"m": {"success": True, "temperature": 1.5}}
        forecasts = {"m": {"fixture": (0.6, 0.3, 0.1)}}
        with patch.object(rolling, "fit_temperature", side_effect=AssertionError("must not fit")):
            scaled = rolling.apply_temperatures(forecasts, temperatures)
        self.assertEqual(scaled["m"]["fixture"], rolling.temperature_scale((0.6, 0.3, 0.1), 1.5))

    def test_holm_and_paired_week_blocks(self):
        self.assertEqual(rolling.holm({"a": 0.01, "b": 0.04, "c": 0.02}),
                         {"a": 0.03, "c": 0.04, "b": 0.04})
        matches = [fixture(0), fixture(1, START + timedelta(days=1)), fixture(2, START + timedelta(days=7)),
                   fixture(3, START + timedelta(days=14))]
        first = {m.match_id: (0.8, 0.1, 0.1) for m in matches}
        second = {m.match_id: (0.5, 0.25, 0.25) for m in matches[:-1]}
        result = rolling.paired_bootstrap(matches, first, second, draws=10000)
        self.assertEqual((result["matches"], result["blocks"], result["draws"]), (3, 2, 10000))
        for metric in ("log_loss", "brier"):
            self.assertLess(result[metric]["difference"], 0)
            self.assertLess(result[metric]["ci95"][1], 0)

    def test_current_season_missing_is_distinct_from_flat_zero(self):
        scored = dict(date="2026-09-05", team1="A", team2="B", score=[0, 0])
        past = dict(date="2026-10-10", team1="B", team2="A")
        future = dict(date="2027-01-01", team1="C", team2="D")
        linked = current.companion_scores("    15:00 A v B   0-0\n    B v A   2-1 (1-0)")
        report = current.audit({"matches": [scored, past, future]}, date(2026, 12, 10), linked)
        self.assertEqual(report["counts"]["score_complete"], 1)
        self.assertEqual(report["counts"]["score_missing"], 2)
        self.assertEqual(report["counts"]["scheduled_future_without_score"], 1)
        self.assertEqual(report["missing_past_count"], 1)
        self.assertEqual(report["counts"]["missing_past_found_in_companion"], 1)
        self.assertTrue(report["flat_zero_zero"][0]["corroborated_by_companion"])
        self.assertFalse(report["flat_zero_zero"][0]["independently_verified"])
        self.assertFalse(report["admitted_to_training"])


if __name__ == "__main__":
    unittest.main()
