"""Check historical date repair and low-sample safeguards with synthetic data."""

from collections import Counter
from datetime import date
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backtest_penaltyblog import Match
from backtest_phase4_coverage import DailyStrength, predictions, route_exclusive, select_fallback, strength_with_prior
from phase4_data import companion_dates, parse_source


class Phase4Tests(unittest.TestCase):
    def test_companion_dates_repair_wrong_calendar_year_and_preserve_raw(self):
        text = b"Fri Aug 9\n  20:00 A FC    2-0 (1-0)   B FC\nSun Jul 26\n  B FC    1-1   A FC\n"
        fixed = companion_dates(text, "2019-20")
        row = dict(team1="B", team2="A", date="2019-07-26", score=[1, 1])
        payload = dict(name="English Premier League 2019/20", matches=[
            dict(team1="A", team2="B", date="2019-08-09", score={"ft": [2, 0]}), row])
        matches, audit, _ = parse_source(json.dumps(payload), 1, "2019-20", fixed)
        self.assertEqual(audit["dates_corrected"], 1)
        self.assertEqual((matches[-1].source_date, matches[-1].day), ("2019-07-26", date(2020, 7, 26)))
        row["score"] = [2, 1]
        with self.assertRaisesRegex(ValueError, "Conflicting full-time score"):
            parse_source(json.dumps(payload), 1, "2019-20", fixed)

    def test_playoff_stage_not_admitted_to_championship_ratings(self):
        regular = dict(team1="A", team2="B", date="2021-08-09", score=[2, 1])
        playoff = dict(regular, date="2022-05-13", stage="Playoffs", score=[0, 2])
        rows, audit, _ = parse_source(json.dumps(dict(
            name="English Championship 2021/22", matches=[regular, playoff])), 2, "2021-22")
        self.assertEqual(len(rows), 1)
        self.assertEqual(audit["issues"]["playoffs_excluded"], 1)
        self.assertNotIn("duplicate_or_self_fixture", audit["issues"])

    def test_prior_is_shrunk_shifted_and_only_applied_to_sparse_team(self):
        config = ("championship", 120, .5, 10)
        self.assertEqual(strength_with_prior(1600, 0, 1700, config), 1480)
        self.assertEqual(strength_with_prior(1600, 5, 1700, config), 1520)
        self.assertEqual(strength_with_prior(1600, 10, 1700, config), 1600)
        self.assertEqual(strength_with_prior(1600, 0, None, config), 1500)

    def test_abstention_fallback_preserves_original_and_never_averages(self):
        original = {"established": (0.4, 0.3, 0.3)}
        fallback = {"established": (0.1, 0.2, 0.7), "new": (0.2, 0.3, 0.5)}
        self.assertEqual(route_exclusive(original, fallback, {"new"}),
                         {"established": original["established"], "new": fallback["new"]})
        with self.assertRaises(ValueError):
            route_exclusive(original, fallback, {"established"})
        with self.assertRaises(ValueError):
            route_exclusive(original, fallback, {"unknown"})

    def test_never_seen_team_has_valid_elo_probability_without_goal_fit(self):
        day = date(2024, 8, 17)
        fixture = Match("game", "2024-25", day, str(day), "", "incumbent", "new", 2, 1, "H")
        snapshot = DailyStrength(day, (fixture,), {"incumbent": 1600}, Counter(incumbent=20),
                                (0.4, 0.3, 0.3))
        elo = (20, 50, 0.6)
        plain = predictions([snapshot], "elo", {}, elo)["game"]
        transfer = predictions([snapshot], ("championship", 120, 0.5, 5), {"new": 1600}, elo)["game"]
        self.assertAlmostEqual(sum(transfer), 1.0)
        self.assertGreater(transfer[0], plain[0])
        _, _, trials, n = select_fallback([snapshot], {"new": 1600}, elo)
        self.assertEqual(n, 1)
        self.assertEqual(trials["elo"][0]["metrics"]["predictions"], 1)


if __name__ == "__main__":
    unittest.main()
