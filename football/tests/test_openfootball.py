"""OpenFootball import and chronology tests using synthetic fixtures only."""

from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backtest_openfootball as backtest
import import_openfootball as importer
from backtest_penaltyblog import Match, ForecastDay


DAY = date(2024, 8, 16)


def fixture(home, away, score, date="2024-08-16"):
    return dict(team1=home, team2=away, date=date, score=score)


def synthetic_payload(rows):
    return json.dumps(dict(name="English Premier League 2024/25", matches=rows)).encode()


class OpenFootballTests(unittest.TestCase):
    def test_score_forms_no_half_time_and_bad_scores(self):
        for score, expected in (
            ({"ft": [2, 1]}, ("complete", 2, 1)),
            ([0, 0], ("complete", 0, 0)),
            ({"ht": [1, 0]}, ("missing", None, None)),
            ([2, None], ("missing", None, None)),
            ([-1, 0], ("invalid", None, None)),
            ([True, 0], ("invalid", None, None)),
            ([1.5, 0], ("invalid", None, None)),
        ):
            with self.subTest(score=score):
                self.assertEqual(importer.full_time(score), expected)

    def test_aliases_duplicate_detection_and_round_robin(self):
        source = synthetic_payload([fixture("A FC", "B FC", [2, 1]), fixture("AFC A", "B FC", [1, 0]),
                                    fixture("B FC", "A FC", {"ft": [0, 0]})])
        names, rows, quality = importer.parse_season(source, "2024-25")
        self.assertEqual(names, {"A FC": "a", "AFC A": "a", "B FC": "b"})
        self.assertEqual(len(rows), 2)
        self.assertEqual(quality["duplicate_fixtures"], 1)
        self.assertEqual(quality["expected_round_robin"], 2)
        self.assertTrue(quality["complete_round_robin"])

    def test_sqlite_keeps_unscored_fixture_out_of_training_and_refuses_overwrite(self):
        source = synthetic_payload([fixture("A", "B", [2, 0]), fixture("B", "A", {"ht": [0, 0]})])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "2024-25").mkdir()
            (path / "2024-25/en.1.json").write_bytes(source)
            db, audit = path / "openfootball.sqlite3", path / "audit.json"
            hashes = {"2024-25": hashlib.sha256(source).hexdigest()}
            with patch.object(importer, "HASHES", hashes):
                report = importer.import_database(path, db, audit)
                with self.assertRaises(FileExistsError):
                    importer.import_database(path, db, path / "other.json")
            self.assertEqual(report["counts"]["fixtures"], 2)
            self.assertEqual(report["counts"]["scored_matches"], 1)
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT home_goals, away_goals, result FROM scored_matches").fetchall(),
                                 [(2, 0, "H")])
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM team_names").fetchone(), (2,))

    def test_pinned_input_rejects_altered_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "2024-25").mkdir()
            (path / "2024-25/en.1.json").write_text("{}")
            db = path / "openfootball.sqlite3"
            with patch.object(importer, "HASHES", {"2024-25": "0" * 64}), self.assertRaisesRegex(ValueError, "SHA-256"):
                importer.import_database(path, db, path / "audit.json")
            self.assertFalse(db.exists())

    def test_elo_batches_same_day_updates_and_uses_only_supplied_history(self):
        def match(key, day, home, away):
            return Match(key, "2024-25", day, day.isoformat(), "", home, away, 2, 1, "H")

        yesterday = DAY - timedelta(days=1)
        history = [match("a", yesterday, "A", "B"), match("b", yesterday, "C", "A")]
        fixture_a = match("next", DAY, "A", "B")
        parameters = (20, 50, 0.6)
        first = backtest.elo_predictions([ForecastDay(DAY, history, [fixture_a], [])], parameters)
        second = backtest.elo_predictions([ForecastDay(DAY, history[::-1], [fixture_a], [])], parameters)
        self.assertEqual(first, second)
        self.assertAlmostEqual(sum(first["next"]), 1)
        ratings = backtest.elo_ratings(history, *parameters)
        self.assertAlmostEqual(sum(ratings.values()), 3 * backtest.INITIAL_ELO)

    def test_metrics_include_all_ten_calibration_bins(self):
        match = Match("id", "2024-25", DAY, DAY.isoformat(), "", "A", "B", 2, 1, "H")
        metrics = backtest.complete_metrics([match], {"id": (0.6, 0.2, 0.2)})
        self.assertEqual(len(metrics["calibration"]["H"]["bins"]), 10)
        self.assertEqual(metrics["calibration"]["H"]["bins"][0]["count"], 0)
        self.assertIsNone(metrics["calibration"]["H"]["bins"][0]["observed_frequency"])


if __name__ == "__main__":
    unittest.main()
