"""Register prospective fixtures and append timestamped forecasts without fitting or scoring."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

TABLES = ("protocol", "evidence", "fixtures", "revisions", "predictions")
SCHEMA = """
CREATE TABLE protocol (id TEXT PRIMARY KEY, digest TEXT NOT NULL UNIQUE, payload TEXT NOT NULL);
CREATE TABLE evidence (
    evidence_id TEXT PRIMARY KEY, source TEXT NOT NULL, kind TEXT NOT NULL,
    url TEXT NOT NULL, permission_reference TEXT NOT NULL, captured_utc TEXT NOT NULL,
    raw_sha256 TEXT NOT NULL, normalized_sha256 TEXT NOT NULL, recorded_utc TEXT NOT NULL
);
CREATE TABLE fixtures (
    match_id TEXT PRIMARY KEY, season TEXT NOT NULL, home TEXT NOT NULL, away TEXT NOT NULL,
    source TEXT NOT NULL, source_id TEXT NOT NULL,
    CHECK (home <> away), UNIQUE (season, home, away), UNIQUE (source, source_id)
);
CREATE TABLE revisions (
    match_id TEXT NOT NULL REFERENCES fixtures, revision INTEGER NOT NULL,
    evidence_id TEXT NOT NULL REFERENCES evidence, status TEXT NOT NULL,
    kickoff_utc TEXT, source_local TEXT, source_timezone TEXT, actual_kickoff_utc TEXT,
    reason TEXT NOT NULL, PRIMARY KEY (match_id, revision)
);
CREATE TABLE predictions (
    match_id TEXT NOT NULL REFERENCES fixtures, model TEXT NOT NULL, version INTEGER NOT NULL,
    schedule_revision INTEGER NOT NULL, model_version TEXT NOT NULL,
    generated_utc TEXT NOT NULL, recorded_utc TEXT NOT NULL,
    protocol_sha256 TEXT NOT NULL, training_sha256 TEXT NOT NULL,
    training_matches INTEGER NOT NULL, home_history INTEGER NOT NULL, away_history INTEGER NOT NULL,
    low_sample INTEGER NOT NULL, probabilities TEXT NOT NULL, reason TEXT NOT NULL,
    PRIMARY KEY (match_id, model, version),
    FOREIGN KEY (match_id, schedule_revision) REFERENCES revisions (match_id, revision)
);
"""
STATES = {
    "scheduled": {"scheduled", "postponed", "canceled", "started", "finished"},
    "postponed": {"scheduled", "canceled", "started", "finished"},
    "started": {"finished"},
    "finished": set(),
    "canceled": set(),
}


def utc(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError("Expected a timestamp with explicit UTC offset")
    return parsed.astimezone(timezone.utc)


def stamp(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def clock():
    return datetime.now(timezone.utc)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def valid_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def fixture_id(season, home, away):
    if not re.fullmatch(r"\d{4}-\d{2}", season) or int(season[5:]) != (int(season[:4]) + 1) % 100:
        raise ValueError("Invalid season")
    if home == away or any(not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", t) for t in (home, away)):
        raise ValueError("Expected distinct canonical team IDs")
    return sha(f"openfootball:en.1:{season}:{home}:{away}".encode())


def connection(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA recursive_triggers = ON")
    return conn


def initialize(path, protocol_bytes):
    protocol = json.loads(protocol_bytes)
    utc(protocol["frozen_at_utc"])
    if protocol["competition"] != "ENG-PL" or protocol["target_fixtures"] != 380:
        raise ValueError("Unexpected competition or cohort size")
    path.touch(mode=0o600, exist_ok=False)
    with closing(connection(path)) as conn:
        conn.executescript(SCHEMA)
        conn.execute("INSERT INTO protocol VALUES (?, ?, ?)",
                     (protocol["protocol_id"], sha(protocol_bytes), protocol_bytes.decode()))
        for table in TABLES:
            for operation in ("UPDATE", "DELETE"):
                conn.execute(f"""
                    CREATE TRIGGER append_only_{table}_{operation.lower()}
                    BEFORE {operation} ON {table}
                    BEGIN SELECT RAISE(ABORT, 'Holdout records are append-only'); END
                """)
        conn.commit()


def load_protocol(conn):
    rows = conn.execute("SELECT digest, payload FROM protocol").fetchall()
    if len(rows) != 1 or sha(rows[0]["payload"].encode()) != rows[0]["digest"]:
        raise ValueError("Protocol lock is missing or damaged")
    return json.loads(rows[0]["payload"]), rows[0]["digest"]


def kickoff_fields(entry):
    scheduled = entry.get("kickoff_utc")
    local_value, zone = entry.get("source_local"), entry.get("source_timezone")
    if scheduled is None:
        if local_value is not None or zone is not None:
            raise ValueError("Incomplete kickoff fields")
        return None
    if not local_value or not zone:
        raise ValueError("Kickoff requires original local time, offset and IANA timezone")
    instant = utc(scheduled)
    local = datetime.fromisoformat(local_value)
    expected = instant.astimezone(ZoneInfo(zone))
    if local.tzinfo is None or local.utcoffset() != expected.utcoffset() or local != expected:
        raise ValueError("Source timezone or local kickoff disagrees with UTC")
    return instant


def latest_revision(conn, match_id):
    return conn.execute("""
        SELECT r.*, e.captured_utc, e.recorded_utc FROM revisions r
        JOIN evidence e USING (evidence_id) WHERE match_id = ?
        ORDER BY revision DESC LIMIT 1
    """, (match_id,)).fetchone()


def insert_fixture_event(conn, snapshot, entry, mid, evidence_id, captured, recorded, freeze):
    if {"score", "full_time", "result", "outcome"} & entry.keys():
        raise ValueError("Fixture registry evidence must not carry outcome labels")
    season, home, away = (entry[k] for k in ("season", "home_team_id", "away_team_id"))
    if entry.get("match_id", mid) != mid:
        raise ValueError("Declared match ID differs from canonical fixture ID")
    source_id = entry["source_fixture_id"]
    if not isinstance(source_id, str) or not source_id.strip():
        raise ValueError("Source fixture ID is missing")
    status = entry["status"]
    kickoff = kickoff_fields(entry)
    actual = utc(entry["actual_kickoff_utc"]) if entry.get("actual_kickoff_utc") else None
    previous = latest_revision(conn, mid)
    if previous is None:
        if status != "scheduled":
            raise ValueError("First registration must be a verified unstarted fixture")
        conn.execute("INSERT INTO fixtures VALUES (?, ?, ?, ?, ?, ?)",
                     (mid, season, home, away, snapshot["provider"], source_id))
    else:
        if captured <= utc(previous["captured_utc"]) or status not in STATES[previous["status"]]:
            raise ValueError("Stale or invalid fixture transition")
        registered = conn.execute("SELECT source, source_id FROM fixtures WHERE match_id = ?", (mid,)).fetchone()
        if tuple(registered) != (snapshot["provider"], source_id):
            raise ValueError("Fixture source identity changed")
        if not entry.get("reason", "").strip():
            raise ValueError("Schedule revision requires a reason")
        if previous["actual_kickoff_utc"] and previous["actual_kickoff_utc"] != (stamp(actual) if actual else None):
            raise ValueError("Conflicting actual kickoff after start was recorded")

    if status == "scheduled" and (kickoff is None or kickoff <= max(freeze, captured, recorded) or actual is not None):
        raise ValueError("Scheduled fixture is not demonstrably future at registration")
    if status in ("started", "finished"):
        if actual is None or actual <= freeze or actual > captured:
            raise ValueError("Observed kickoff must be after freeze and no later than source capture")
    elif actual is not None:
        raise ValueError("An unstarted fixture cannot have an actual kickoff")
    version = 1 if previous is None else previous["revision"] + 1
    if previous and (status, stamp(kickoff) if kickoff else None, stamp(actual) if actual else None) == (
            previous["status"], previous["kickoff_utc"], previous["actual_kickoff_utc"]):
        return False
    conn.execute("INSERT INTO revisions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (mid, version, evidence_id, status, stamp(kickoff) if kickoff else None,
                  entry.get("source_local"), entry.get("source_timezone"), stamp(actual) if actual else None,
                  entry.get("reason") or "initial verified registration"))
    return True


def ingest(conn, snapshot_bytes, original_bytes, now=clock):
    snapshot = json.loads(snapshot_bytes)
    protocol, _ = load_protocol(conn)
    freeze = utc(protocol["frozen_at_utc"])
    captured = utc(snapshot["captured_utc"])
    page = urlsplit(snapshot["url"])
    if (snapshot["competition"] != protocol["competition"]
            or snapshot["kind"] not in protocol["source_policy"]["allowed_types"]
            or page.scheme != "https" or not page.hostname or page.username
            or not snapshot["permission_reference"].strip() or not snapshot["provider"].strip()
            or snapshot["raw_sha256"] != sha(original_bytes)):
        raise ValueError("Fixture snapshot lacks approved provenance or its raw hash is wrong")
    if snapshot["kind"] == "official" and page.hostname not in {
            "premierleague.com", "www.premierleague.com", "api.premierleague.com"}:
        raise ValueError("Official snapshot URL is not a Premier League domain")
    conn.execute("BEGIN IMMEDIATE")
    with conn:
        recorded = now()
        if not freeze <= captured <= recorded:
            raise ValueError("Source capture must be after freeze and no later than recording")
        evidence_id = sha(snapshot_bytes)
        conn.execute("INSERT INTO evidence VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (evidence_id, snapshot["provider"], snapshot["kind"], snapshot["url"],
                      snapshot["permission_reference"], stamp(captured), snapshot["raw_sha256"],
                      evidence_id, stamp(recorded)))
        seen, changed = set(), 0
        if not isinstance(snapshot["fixtures"], list) or not snapshot["fixtures"]:
            raise ValueError("Provide at least one fixture")
        for item in snapshot["fixtures"]:
            mid = fixture_id(item["season"], item["home_team_id"], item["away_team_id"])
            if mid in seen:
                raise ValueError("Duplicate fixture ID in one snapshot")
            seen.add(mid)
            changed += insert_fixture_event(conn, snapshot, item, mid, evidence_id, captured, recorded, freeze)
    return changed


def training_counts(data, forbidden, day, freeze, protocol):
    training = json.loads(data)
    metadata = training["source"]
    freeze_date = freeze.astimezone(ZoneInfo(protocol["training"]["football_day_timezone"])).date()
    if (not valid_sha(metadata["snapshot_sha256"]) or not metadata["permission_reference"].strip()
            or utc(metadata["evidence_captured_utc"]) > freeze):
        raise ValueError("Training source was not evidenced and admitted at freeze")
    earliest = day - timedelta(days=protocol["training"]["window_days"])
    ids, teams = set(), Counter()
    for row in training["results"]:
        mid = fixture_id(row["season"], row["home_team_id"], row["away_team_id"])
        match_day = date.fromisoformat(row["match_date"])
        if (mid != row["match_id"] or mid in forbidden or mid in ids or not earliest <= match_day < day
                or match_day >= freeze_date or utc(row["available_utc"]) > freeze):
            raise ValueError("Training history includes a holdout, duplicate, same-day or unavailable result")
        goals = row["full_time"]
        if len(goals) != 2 or any(type(goal) is not int or goal < 0 for goal in goals):
            raise ValueError("Training requires verified completed scores")
        ids.add(mid)
        teams.update((row["home_team_id"], row["away_team_id"]))
    return len(ids), teams


def record_prediction(conn, submitted, training_bytes, now=clock):
    protocol, protocol_sha = load_protocol(conn)
    model = submitted["model"]
    if (submitted["model_version"] != protocol["models"][model]["version"]
            or submitted["protocol_sha256"] != protocol_sha):
        raise ValueError("Forecast does not use the frozen model and protocol")
    generated = utc(submitted["generated_utc"])
    freeze = utc(protocol["frozen_at_utc"])
    raw = submitted["probabilities"]
    if (len(raw) != 3 or any(type(p) not in (int, float) or p < 0 or p > 1 for p in raw)
            or not math.isclose(sum(raw), 1, rel_tol=0, abs_tol=1e-9)):
        raise ValueError("Expected H/D/A probabilities summing to one")
    mid = submitted["match_id"]
    conn.execute("BEGIN IMMEDIATE")
    with conn:
        recorded = now()
        schedule = latest_revision(conn, mid)
        if schedule is None or schedule["status"] != "scheduled" or schedule["revision"] != submitted["schedule_revision"]:
            raise ValueError("Forecast requires the current verified schedule revision")
        kickoff = utc(schedule["kickoff_utc"])
        if not max(freeze, utc(schedule["recorded_utc"])) <= generated <= recorded < kickoff:
            raise ValueError("Forecast was generated or recorded outside the pre-kickoff interval")
        if submitted["training_sha256"] != sha(training_bytes):
            raise ValueError("Training byte digest is inconsistent")
        forbidden = {row["match_id"] for row in conn.execute("SELECT match_id FROM fixtures")}
        local_day = kickoff.astimezone(ZoneInfo(protocol["training"]["football_day_timezone"])).date()
        count, teams = training_counts(training_bytes, forbidden, local_day, freeze, protocol)
        row = conn.execute("SELECT home, away FROM fixtures WHERE match_id = ?", (mid,)).fetchone()
        home, away = teams[row["home"]], teams[row["away"]]
        low = min(home, away) < protocol["training"]["minimum_team_appearances_goal_models"]
        if count < protocol["training"]["minimum_matches"] or (model != "elo" and low):
            raise ValueError("Locked historical sample rules require abstention")
        old = conn.execute("SELECT MAX(version) FROM predictions WHERE match_id = ? AND model = ?",
                           (mid, model)).fetchone()[0]
        version = submitted["version"]
        reason = submitted.get("reason", "").strip()
        if type(version) is not int or version != (old or 0) + 1 or (old and not reason):
            raise ValueError("Use a new sequential prediction version and give the revision reason")
        conn.execute("INSERT INTO predictions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (mid, model, version, schedule["revision"], submitted["model_version"], stamp(generated),
                      stamp(recorded), protocol_sha, submitted["training_sha256"], count, home, away, low,
                      json.dumps(raw), reason))


def manifest(conn, as_of=clock):
    if [tuple(r) for r in conn.execute("PRAGMA integrity_check")] != [("ok",)] or conn.execute(
            "PRAGMA foreign_key_check").fetchone():
        raise ValueError("Ledger integrity or foreign-key check failed")
    protocol, lock = load_protocol(conn)
    fixtures = []
    for fixture in conn.execute("SELECT * FROM fixtures ORDER BY match_id"):
        mid = fixture["match_id"]
        history = [dict(row) for row in conn.execute(
            "SELECT * FROM revisions WHERE match_id = ? ORDER BY revision", (mid,))]
        if (not history or mid != fixture_id(fixture["season"], fixture["home"], fixture["away"])
                or [r["revision"] for r in history] != list(range(1, len(history) + 1))):
            raise ValueError("Fixture key or schedule revision history is inconsistent")
        actual = history[-1]["actual_kickoff_utc"]
        forecasts = []
        for p in conn.execute("SELECT * FROM predictions WHERE match_id = ? ORDER BY model, version", (mid,)):
            row = dict(p)
            row["probabilities"] = json.loads(row["probabilities"])
            row["before_actual_kickoff"] = None if actual is None else (
                max(utc(row["generated_utc"]), utc(row["recorded_utc"])) < utc(actual))
            forecasts.append(row)
        fixtures.append(dict(fixture, revisions=history, predictions=forecasts))
    actual_order = sorted((f for f in fixtures if f["revisions"][-1]["actual_kickoff_utc"]),
                          key=lambda f: (f["revisions"][-1]["actual_kickoff_utc"], f["match_id"]))
    scheduled_order = sorted((f for f in fixtures if f["revisions"][-1]["status"] == "scheduled"),
                             key=lambda f: (f["revisions"][-1]["kickoff_utc"], f["match_id"]))
    return dict(protocol_id=protocol["protocol_id"], protocol_sha256=lock, frozen_at_utc=protocol["frozen_at_utc"],
                target_fixtures=protocol["target_fixtures"], as_of_utc=stamp(as_of()),
                status="registration_open" if fixtures else "blocked_no_verified_schedule",
                fixtures=fixtures,
                evidence=[dict(r) for r in conn.execute("SELECT * FROM evidence ORDER BY recorded_utc, evidence_id")],
                scheduled_queue=[f["match_id"] for f in scheduled_order],
                observed_start_order=[f["match_id"] for f in actual_order[:protocol["target_fixtures"]]],
                official_cohort_finalized=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init").add_argument("--protocol", type=Path, required=True)
    add = commands.add_parser("ingest")
    add.add_argument("--snapshot", type=Path, required=True)
    add.add_argument("--raw", type=Path, required=True)
    forecast = commands.add_parser("forecast")
    forecast.add_argument("--record", type=Path, required=True)
    forecast.add_argument("--training", type=Path, required=True)
    commands.add_parser("export").add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    if args.ledger.resolve().is_relative_to(root) or (
            args.command == "export" and args.output.resolve().is_relative_to(root)):
        parser.error("Keep the ledger and private exports outside the repository")
    try:
        if args.command == "init":
            initialize(args.ledger, args.protocol.read_bytes())
            return
        if not args.ledger.is_file():
            raise ValueError("Initialize the ledger first")
        with closing(connection(args.ledger)) as conn:
            if args.command == "ingest":
                print(f"Fixture revisions appended: {ingest(conn, args.snapshot.read_bytes(), args.raw.read_bytes())}")
            elif args.command == "forecast":
                record_prediction(conn, json.loads(args.record.read_bytes()), args.training.read_bytes())
            else:
                conn.execute("BEGIN")
                with args.output.open("x", encoding="utf-8") as output:
                    json.dump(manifest(conn), output, indent=2, ensure_ascii=False, allow_nan=False)
    except (KeyError, TypeError, ValueError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"Holdout operation failed: {error}\n")


if __name__ == "__main__":
    main()
