"""Audit fixture snapshot quality without importing any record into a holdout ledger."""

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

FIELDS = (
    "matchDateTimeUTC", "timeZoneID", "matchIsFinished", "lastUpdateDateTime",
    "matchID", "team1.teamId", "team1.teamName", "team2.teamId", "team2.teamName",
    "group.groupID", "group.groupName", "group.groupOrderID",
)
WINDOWS_ZONES = {"W. Europe Standard Time": "Europe/Berlin", "GMT Standard Time": "Europe/London"}
METRIC_DESCRIPTION = {
    "future_unfinished_at_capture": "Later than both the freeze and capture, with the provider's explicit false flag.",
    "past_unfinished_at_capture": "At or before capture with a false flag; could be in progress, postponed or stale.",
    "future_marked_finished": "A date after capture with a true flag is a consistency error.",
    "full_double_round_robin_structure": "380 rows, 20 teams, unique source match IDs, and each ordered team pairing exactly once.",
    "authoritative_state_verified": "The API flag alone cannot establish pre-match or actual kickoff status.",
}


def iso_time(value):
    if not isinstance(value, str) or not value.strip() or len(value) <= 10:
        return None
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def strict_utc(value):
    parsed = iso_time(value)
    return parsed if parsed is not None and parsed.utcoffset() == timedelta(0) else None


def field(row, path):
    for part in path.split("."):
        if not isinstance(row, dict):
            return None
        row = row.get(part)
    return row


def zone_info(value):
    if isinstance(value, str) and value:
        try:
            return ZoneInfo(WINDOWS_ZONES.get(value, value))
        except (ValueError, ZoneInfoNotFoundError):
            pass
    return None


def positive_int(value):
    return type(value) is int and value > 0


def complete_text(value):
    return isinstance(value, str) and bool(value.strip())


def field_present(value):
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def valid_value(path, value):
    if path == "matchDateTimeUTC":
        return strict_utc(value) is not None
    if path == "lastUpdateDateTime":
        return iso_time(value) is not None
    if path == "matchIsFinished":
        return type(value) is bool
    if path == "timeZoneID":
        return zone_info(value) is not None
    if path == "group.groupOrderID":
        return positive_int(value) and value <= 38
    if path.endswith(("ID", "Id")):
        return positive_int(value)
    return complete_text(value)


def local_time_agrees(row, kickoff, zone):
    local = iso_time(row.get("matchDateTime"))
    if local is None:
        return None
    expected = kickoff.astimezone(zone)
    if local.tzinfo is None:
        return local == expected.replace(tzinfo=None)
    return local == expected and local.utcoffset() == expected.utcoffset()


def blank_measurement():
    return dict(rows=None, field_completeness={key: None for key in FIELDS},
                fixture_metrics={key: None for key in (
                    "teams", "unique_match_ids", "duplicate_id_rows", "duplicate_ordered_pair_rows", "rounds",
                    "league_shortcuts", "league_names", "declared_seasons", "same_london_day_team_conflicts",
                    "future_unfinished_after_freeze", "future_unfinished_at_capture", "past_unfinished_at_capture",
                    "future_marked_finished", "finished_at_capture", "finished_missing_reported_full_time",
                    "outside_season_kickoffs", "utc_conflicting_local_time", "invalid_utc_timestamp",
                    "naive_utc_field_timestamp", "last_update_with_explicit_offset",
                    "future_last_update_with_offset", "last_update_age_hours_range",
                    "full_double_round_robin_structure")},
                authoritative_state_verified=False)


def audit_openligadb(raw, freeze, captured, season_start=2026):
    if captured < freeze:
        raise ValueError("Audit capture predates the holdout freeze")
    rows = json.loads(raw)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Expected an OpenLigaDB fixture array")
    counts = {name: Counter(present=0, valid=0) for name in FIELDS}
    metrics = Counter()
    ids, pairs, teams, rounds = Counter(), Counter(), set(), Counter()
    daily_appearances = Counter()
    competitions = {field: Counter() for field in ("leagueShortcut", "leagueName", "leagueSeason")}
    update_ages = []
    london = ZoneInfo("Europe/London")
    for row in rows:
        for name, count in counts.items():
            value = field(row, name)
            count["present"] += field_present(value)
            count["valid"] += valid_value(name, value)
        mid = row.get("matchID")
        if positive_int(mid):
            ids[mid] += 1
        home, away = field(row, "team1.teamId"), field(row, "team2.teamId")
        if positive_int(home) and positive_int(away):
            pairs[(home, away)] += 1
            teams.update((home, away))
        for name, occurrences in competitions.items():
            value = row.get(name)
            if complete_text(value) or positive_int(value):
                occurrences[str(value)] += 1
        order = field(row, "group.groupOrderID")
        if valid_value("group.groupOrderID", order):
            rounds[order] += 1
        update = iso_time(row.get("lastUpdateDateTime"))
        if update is not None and update.tzinfo is not None:
            metrics["last_update_with_explicit_offset"] += 1
            metrics["future_last_update_with_offset"] += update > captured
            update_ages.append((captured - update).total_seconds() / 3600)
        claimed = iso_time(row.get("matchDateTimeUTC"))
        kickoff = strict_utc(row.get("matchDateTimeUTC"))
        if kickoff is None:
            metrics["naive_utc_field_timestamp"] += claimed is not None and claimed.tzinfo is None
            metrics["invalid_utc_timestamp"] += 1
            continue
        first = datetime(season_start, 7, 1, tzinfo=timezone.utc)
        end = datetime(season_start + 1, 7, 1, tzinfo=timezone.utc)
        metrics["outside_season_kickoffs"] += not first <= kickoff < end
        if positive_int(home) and positive_int(away):
            local_day = kickoff.astimezone(london).date()
            daily_appearances.update(((local_day, home), (local_day, away)))
        zone = zone_info(row.get("timeZoneID"))
        if zone is not None:
            metrics["utc_conflicting_local_time"] += local_time_agrees(row, kickoff, zone) is False
        finished = row.get("matchIsFinished")
        if finished is True:
            metrics["future_marked_finished"] += kickoff > captured
            metrics["finished_at_capture"] += kickoff <= captured
            reported = row.get("matchResults")
            full_time = isinstance(reported, list) and any(
                isinstance(r, dict) and r.get("resultTypeID") == 2 and
                all(type(r.get(k)) is int and r[k] >= 0 for k in ("pointsTeam1", "pointsTeam2"))
                for r in reported)
            metrics["finished_missing_reported_full_time"] += not full_time
        elif finished is False:
            metrics["future_unfinished_after_freeze"] += kickoff > freeze
            metrics["future_unfinished_at_capture"] += kickoff > captured
            metrics["past_unfinished_at_capture"] += kickoff <= captured

    round_robin = (len(rows) == len(ids) == 380 and len(teams) == 20
                   and pairs == Counter({(h, a): 1 for h in teams for a in teams if h != a}))
    totals = {key: metrics[key] for key in blank_measurement()["fixture_metrics"]}
    totals.update(teams=len(teams), unique_match_ids=len(ids),
                  duplicate_id_rows=sum(n - 1 for n in ids.values()),
                  duplicate_ordered_pair_rows=sum(n - 1 for n in pairs.values()),
                  same_london_day_team_conflicts=sum(n - 1 for n in daily_appearances.values()),
                  league_shortcuts=dict(competitions["leagueShortcut"]),
                  league_names=dict(competitions["leagueName"]),
                  declared_seasons=dict(competitions["leagueSeason"]),
                  last_update_age_hours_range=[min(update_ages), max(update_ages)] if update_ages else None,
                  rounds=dict(sorted(rounds.items())), full_double_round_robin_structure=round_robin)
    return dict(rows=len(rows), field_completeness={
                    name: dict(count, present_fraction=count["present"] / len(rows) if rows else None,
                               valid_fraction=count["valid"] / len(rows) if rows else None)
                    for name, count in counts.items()},
                fixture_metrics=totals, authoritative_state_verified=False,
                response_bytes=len(raw), response_sha256=hashlib.sha256(raw).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--response", type=Path, required=True, help="Saved, authorized OpenLigaDB JSON response")
    parser.add_argument("--freeze", type=strict_utc, required=True)
    parser.add_argument("--captured", type=strict_utc, required=True)
    args = parser.parse_args()
    if args.freeze is None or args.captured is None:
        parser.error("Use offset-explicit UTC timestamps")
    print(json.dumps(audit_openligadb(args.response.read_bytes(), args.freeze, args.captured), indent=2))


if __name__ == "__main__":
    main()
