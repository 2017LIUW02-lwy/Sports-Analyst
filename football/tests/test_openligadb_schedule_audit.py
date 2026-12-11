"""Synthetic tests for non-authoritative fixture snapshot audits."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_openligadb_schedule import audit_openligadb, blank_measurement

FREEZE = datetime(2026, 12, 11, 6, 53, 43, tzinfo=timezone.utc)
CAPTURE = datetime(2026, 12, 11, 9, 10, 9, tzinfo=timezone.utc)


def fixture(**changes):
    return dict(dict(matchID=1, matchDateTimeUTC="2026-12-12T15:00:00Z",
                     matchDateTime="2026-12-12T16:00:00", timeZoneID="W. Europe Standard Time",
                     matchIsFinished=False, lastUpdateDateTime="2026-12-11T10:00:00",
                     team1=dict(teamId=10, teamName="Home"), team2=dict(teamId=20, teamName="Away"),
                     group=dict(groupID=45, groupName="Week 15", groupOrderID=15)), **changes)


class FixtureAuditTests(unittest.TestCase):
    def audit(self, *rows):
        return audit_openligadb(json.dumps(rows).encode(), FREEZE, CAPTURE)

    def test_blocked_snapshot_has_unknown_not_zero_counts(self):
        unavailable = blank_measurement()
        self.assertIsNone(unavailable["rows"])
        self.assertIsNone(unavailable["field_completeness"]["matchDateTimeUTC"])
        self.assertIsNone(unavailable["fixture_metrics"]["past_unfinished_at_capture"])

    def test_finished_flag_and_freeze_are_distinct_from_earlier_kickoff(self):
        a = self.audit(fixture(), fixture(matchID=2, matchDateTimeUTC="2026-12-11T08:00:00Z"),
                       fixture(matchID=3, matchDateTimeUTC="2026-12-10T08:00:00Z"),
                       fixture(matchID=4, matchIsFinished=True))
        metrics = a["fixture_metrics"]
        self.assertEqual(metrics["future_unfinished_after_freeze"], 2)
        self.assertEqual(metrics["future_unfinished_at_capture"], 1)
        self.assertEqual(metrics["past_unfinished_at_capture"], 2)
        self.assertEqual(metrics["future_marked_finished"], 1)
        self.assertFalse(a["authoritative_state_verified"])

    def test_utc_and_zone_and_update_completeness_are_independent(self):
        a = self.audit(fixture(),
                       fixture(matchID=2, timeZoneID="Unknown TZ", matchDateTimeUTC="2026-12-12T16:00:00"),
                       fixture(matchID=3, matchDateTime="2026-12-12T15:00:00",
                               lastUpdateDateTime="2026-12-13T12:00:00Z", matchIsFinished="false"))
        fields = a["field_completeness"]
        self.assertEqual((fields["matchDateTimeUTC"]["present"], fields["matchDateTimeUTC"]["valid"]), (3, 2))
        self.assertEqual(fields["timeZoneID"]["valid"], 2)
        self.assertEqual(fields["matchIsFinished"]["valid"], 2)
        self.assertEqual(fields["lastUpdateDateTime"]["valid"], 3)
        self.assertEqual(a["fixture_metrics"]["utc_conflicting_local_time"], 1)
        self.assertEqual(a["fixture_metrics"]["future_last_update_with_offset"], 1)

    def test_duplicates_bad_dates_and_raw_hash(self):
        rows = [fixture(), fixture(matchDateTimeUTC="2027-10-15T12:00:00Z"),
                fixture(matchID=2, matchDateTimeUTC=None)]
        raw = json.dumps(rows, indent=2).encode()
        a = audit_openligadb(raw, FREEZE, CAPTURE)
        self.assertEqual(a["response_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(a["fixture_metrics"]["duplicate_id_rows"], 1)
        self.assertEqual(a["fixture_metrics"]["duplicate_ordered_pair_rows"], 2)
        self.assertEqual(a["fixture_metrics"]["outside_season_kickoffs"], 1)

    def test_season_completeness_uses_actual_double_round_robin_pairs(self):
        rows = [fixture(matchID=100*home+away, team1={"teamId": home, "teamName": str(home)},
                        team2={"teamId": away, "teamName": str(away)})
                for home in range(1, 21) for away in range(1, 21) if home != away]
        self.assertTrue(self.audit(*rows)["fixture_metrics"]["full_double_round_robin_structure"])
        self.assertFalse(self.audit(*rows[:-1], rows[0])["fixture_metrics"]["full_double_round_robin_structure"])

    def test_empty_array_is_different_from_malformed_api_response(self):
        self.assertEqual(self.audit()["rows"], 0)
        with self.assertRaisesRegex(ValueError, "fixture array"):
            audit_openligadb(b'{"error":"league not found"}', FREEZE, CAPTURE)


if __name__ == "__main__":
    unittest.main()
