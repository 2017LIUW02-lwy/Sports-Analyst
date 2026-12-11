"""Synthetic validation of holdout enrolment, isolation and append-only records."""

from datetime import timedelta
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from holdout import registry as reg
from holdout.screen_openfootball import screen

PROTOCOL_BYTES = (Path(__file__).resolve().parents[1] / "holdout/protocol.json").read_bytes()
PROTOCOL = json.loads(PROTOCOL_BYTES)
FREEZE = reg.utc(PROTOCOL["frozen_at_utc"])


def at(minutes):
    return FREEZE + timedelta(minutes=minutes)


def kickoff(value):
    return dict(kickoff_utc=reg.stamp(value), source_local=value.isoformat(), source_timezone="UTC")


def fixture(**updates):
    return dict(dict(season="2026-27", home_team_id="home", away_team_id="away",
                     source_fixture_id="official-123", status="scheduled", **kickoff(at(500))), **updates)


def result(season, home, away, day, available=-60):
    return dict(match_id=reg.fixture_id(season, home, away), season=season, home_team_id=home,
                away_team_id=away, match_date=day, available_utc=reg.stamp(at(available)), full_time=[1, 0])


class HoldoutTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "test.sqlite3"
        reg.initialize(self.path, PROTOCOL_BYTES)
        self.conn = reg.connection(self.path)
        self.addCleanup(self.conn.close)
        self.mid = reg.fixture_id("2026-27", "home", "away")
        self.training_results = [result("2025-26", "home", f"other-{i}", "2026-01-01") for i in range(10)]
        self.training_results += [result("2025-26", "away", f"other-{i}", "2026-01-02") for i in range(10)]
        self.training_results += [result("2025-26", "old", f"other-{i}", "2026-01-03") for i in range(180)]

    def snapshot(self, rows, captured=1, recorded=2, kind="official", claim=None):
        raw = b"original schedule response"
        value = dict(competition="ENG-PL", provider="synthetic-PL", kind=kind,
                     url="https://www.premierleague.com/en/matches",
                     permission_reference="synthetic test permission",
                     captured_utc=reg.stamp(at(captured)), raw_sha256=claim or reg.sha(raw), fixtures=rows)
        return reg.ingest(self.conn, json.dumps(value).encode(), raw, now=lambda: at(recorded))

    def training(self, extra=()):
        return json.dumps(dict(source=dict(snapshot_sha256="a" * 64,
                                           permission_reference="synthetic approved archive",
                                           evidence_captured_utc=reg.stamp(at(-1))),
                               results=[*self.training_results, *extra])).encode()

    def forecast(self, training=None, generated=3, recorded=4, version=1, revision=1, reason=""):
        training = self.training() if training is None else training
        value = dict(match_id=self.mid, model="poisson", model_version="phase6-poisson-v1",
                     protocol_sha256=reg.sha(PROTOCOL_BYTES), training_sha256=reg.sha(training),
                     schedule_revision=revision, version=version, generated_utc=reg.stamp(at(generated)),
                     probabilities=[0.5, 0.2, 0.3], reason=reason)
        reg.record_prediction(self.conn, value, training, now=lambda: at(recorded))

    def test_kickoff_must_be_strictly_after_freeze_and_registration(self):
        for minutes in (-1, 0, 2):
            with self.subTest(minutes=minutes), self.assertRaisesRegex(ValueError, "not demonstrably future"):
                self.snapshot([fixture(**kickoff(at(minutes)))])
        self.assertEqual(self.conn.execute("SELECT count(*) FROM fixtures").fetchone()[0], 0)
        self.assertEqual(self.snapshot([fixture()]), 1)

    def test_missing_or_inconsistent_timezone_and_unverified_sources_rejected(self):
        with self.assertRaisesRegex(ValueError, "Source timezone"):
            self.snapshot([fixture(source_timezone="Asia/Shanghai")])
        with self.assertRaisesRegex(ValueError, "approved provenance"):
            self.snapshot([fixture()], kind="community_candidate")
        with self.assertRaisesRegex(ValueError, "raw hash"):
            self.snapshot([fixture()], claim="0" * 64)

    def test_status_finished_or_outcome_cannot_start_a_registration(self):
        with self.assertRaisesRegex(ValueError, "First registration"):
            self.snapshot([fixture(status="finished", actual_kickoff_utc=reg.stamp(at(-1)))])
        with self.assertRaisesRegex(ValueError, "outcome labels"):
            self.snapshot([fixture(score=[0, 0])])

    def test_duplicate_fixture_rolls_back_entire_snapshot(self):
        with self.assertRaisesRegex(ValueError, "Duplicate fixture"):
            self.snapshot([fixture(), fixture()])
        self.assertEqual(self.conn.execute("SELECT count(*) FROM evidence").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM revisions").fetchone()[0], 0)

    def test_prediction_generation_and_recording_must_both_precede_kickoff(self):
        self.snapshot([fixture()])
        with self.assertRaisesRegex(ValueError, "outside the pre-kickoff"):
            self.forecast(generated=500, recorded=500)
        with self.assertRaisesRegex(ValueError, "outside the pre-kickoff"):
            self.forecast(generated=499, recorded=501)
        with self.assertRaisesRegex(ValueError, "outside the pre-kickoff"):
            self.forecast(generated=1)
        self.forecast()
        self.assertEqual(self.conn.execute("SELECT count(*) FROM predictions").fetchone()[0], 1)

    def test_postponement_and_reschedule_append_same_fixture_and_preserve_predictions(self):
        self.snapshot([fixture()])
        self.forecast()
        self.snapshot([fixture(status="postponed", kickoff_utc=None, source_local=None, source_timezone=None,
                               reason="weather delay")], captured=5, recorded=6)
        with self.assertRaisesRegex(ValueError, "current verified schedule"):
            self.forecast(generated=7, recorded=8, version=2, revision=2, reason="delay")
        self.snapshot([fixture(**kickoff(at(1000)), reason="new kickoff")], captured=7, recorded=8)
        self.forecast(generated=9, recorded=10, version=2, revision=3, reason="fresh schedule")
        exported = reg.manifest(self.conn, as_of=lambda: at(11))
        self.assertEqual(len(exported["fixtures"]), 1)
        self.assertEqual([r["status"] for r in exported["fixtures"][0]["revisions"]],
                         ["scheduled", "postponed", "scheduled"])
        self.assertEqual([r["schedule_revision"] for r in exported["fixtures"][0]["predictions"]], [1, 3])

    def test_actual_kickoff_audit_invalidates_later_record_without_erasing_it(self):
        self.snapshot([fixture()])
        self.forecast(generated=5, recorded=7)
        self.snapshot([fixture(status="started", actual_kickoff_utc=reg.stamp(at(6)),
                               reason="verified actual kickoff precedes the scheduled time")], captured=8, recorded=9)
        item = reg.manifest(self.conn)["fixtures"][0]["predictions"][0]
        self.assertFalse(item["before_actual_kickoff"])
        self.assertEqual(item["recorded_utc"], reg.stamp(at(7)))

    def test_holdout_ids_and_unavailable_scores_cannot_enter_training(self):
        self.snapshot([fixture()])
        held_out = result("2026-27", "home", "away", "2026-12-10")
        unavailable = result("2026-27", "home", "other", "2026-12-10", available=15)
        for example in (held_out, unavailable):
            with self.subTest(row=example), self.assertRaisesRegex(ValueError, "Training history"):
                self.forecast(training=self.training([example]))

    def test_same_london_day_results_are_excluded_even_if_in_utc_previous_day(self):
        day = reg.date.fromisoformat("2026-08-20")
        historical_freeze = reg.utc("2026-08-21T03:00:00Z")
        row = result("2026-27", "A".lower(), "B".lower(), str(day))
        row["available_utc"] = "2026-08-19T23:45:00Z"
        data = dict(source=dict(snapshot_sha256="a" * 64, permission_reference="synthetic",
                                evidence_captured_utc="2026-08-20T01:00:00Z"), results=[row])
        with self.assertRaisesRegex(ValueError, "same-day"):
            reg.training_counts(json.dumps(data).encode(), set(), day, historical_freeze, PROTOCOL)

    def test_prediction_versions_are_append_only(self):
        self.snapshot([fixture()])
        self.forecast()
        with self.assertRaisesRegex(ValueError, "new sequential"):
            self.forecast()
        with self.assertRaisesRegex(ValueError, "revision reason"):
            self.forecast(version=2)
        self.forecast(version=2, generated=5, recorded=6, reason="corrected input before kickoff")
        for sql in ("UPDATE predictions SET probabilities = '[]'", "DELETE FROM predictions",
                    "INSERT OR REPLACE INTO predictions SELECT * FROM predictions WHERE version = 1"):
            with self.subTest(sql=sql), self.assertRaisesRegex(sqlite3.IntegrityError, "append-only"):
                self.conn.execute(sql)
            self.conn.rollback()
        self.assertEqual(self.conn.execute("SELECT count(*) FROM predictions").fetchone()[0], 2)

    def test_cc0_candidate_screen_excludes_past_missing_scores_without_inventing_times(self):
        payload = dict(name="English Premier League 2026/27", matches=[
            dict(date="2026-12-10", time="20:00", team1="A FC", team2="B FC"),
            dict(date="2026-12-12", time="15:00", team1="B FC", team2="A FC"),
        ])
        audit = screen(payload, "2026-27", FREEZE, at(1))
        self.assertEqual(audit["past_missing_excluded"], 1)
        self.assertEqual(audit["verified_for_enrolment"], 0)
        self.assertIsNone(audit["candidates"][0]["kickoff_utc"])
        self.assertIsNone(audit["candidates"][0]["source_timezone"])


if __name__ == "__main__":
    unittest.main()
