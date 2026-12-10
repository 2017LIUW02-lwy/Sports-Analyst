"""Import the pinned CC0 OpenFootball Premier League files to a new SQLite database."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unicodedata

REPOSITORY = "https://github.com/openfootball/football.json"
COMMIT = "e0819dc1af0f2e38c95e7c402529725d16316b71"
LICENSE = "CC0-1.0"
HASHES = {
    "2021-22": "fbdfd426fa18fa2f8630b77de87c082734da495ac4668d6d72f29f76b73b9564",
    "2022-23": "8d09f0f9846981626cdfec48903e1f21e7c79aabe6f92535c9e092e8e79b808b",
    "2023-24": "03e13eafbf78dfe00d7e89dd3bf6643986eb6e8fd86c7664aeb8c5bc0bed88d0",
    "2024-25": "c3d18f552d83382cd4b6b21127adbbfe38e7f8618ddc979fb5404f2df07d0a75",
    "2025-26": "d6070bdf731546ccf97767f062e8af4bd26dd309dee69f6092025bf9c78f43c1",
}
SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE sources (
    season TEXT PRIMARY KEY, url TEXT NOT NULL, git_commit TEXT NOT NULL,
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64), byte_count INTEGER NOT NULL,
    license TEXT NOT NULL, quality_json TEXT NOT NULL CHECK (json_valid(quality_json))
) STRICT;
CREATE TABLE teams (
    team_id TEXT PRIMARY KEY, display_name TEXT NOT NULL
) STRICT;
CREATE TABLE team_names (
    source_name TEXT PRIMARY KEY, team_id TEXT NOT NULL REFERENCES teams
) STRICT;
CREATE TABLE fixtures (
    match_id TEXT PRIMARY KEY, season TEXT NOT NULL REFERENCES sources,
    source_record INTEGER NOT NULL, source_date TEXT NOT NULL, source_time TEXT,
    match_date TEXT NOT NULL,
    home_name TEXT NOT NULL REFERENCES team_names, away_name TEXT NOT NULL REFERENCES team_names,
    home_team_id TEXT NOT NULL REFERENCES teams, away_team_id TEXT NOT NULL REFERENCES teams,
    home_goals INTEGER CHECK (home_goals >= 0), away_goals INTEGER CHECK (away_goals >= 0),
    score_status TEXT NOT NULL CHECK (score_status IN ('complete', 'missing', 'invalid')),
    raw_json TEXT NOT NULL CHECK (json_valid(raw_json)),
    CHECK (home_team_id <> away_team_id),
    CHECK ((score_status = 'complete' AND home_goals IS NOT NULL AND away_goals IS NOT NULL)
           OR (score_status <> 'complete' AND home_goals IS NULL AND away_goals IS NULL)),
    UNIQUE (season, home_team_id, away_team_id), UNIQUE (season, source_record)
) STRICT;
CREATE VIEW scored_matches AS
SELECT *, CASE WHEN home_goals > away_goals THEN 'H' WHEN home_goals < away_goals THEN 'A'
               ELSE 'D' END AS result
FROM fixtures WHERE score_status = 'complete';
"""


def team_id(source_name):
    normalized = unicodedata.normalize("NFKC", source_name).casefold().strip()
    normalized = re.sub(r"^(?:afc|fc)\s+|\s+(?:afc|fc)$", "", normalized)
    slug = re.sub(r"[^\w]+", "-", normalized).strip("-")
    if not slug:
        raise ValueError("Empty standardized team name")
    return slug


def full_time(score):
    values = score.get("ft") if isinstance(score, dict) else score
    if values is None or values == []:
        return "missing", None, None
    if not isinstance(values, list) or len(values) != 2:
        return "invalid", None, None
    if any(g is not None and (type(g) is not int or g < 0) for g in values):
        return "invalid", None, None
    if any(g is None for g in values):
        return "missing", None, None
    return "complete", *values


def parse_season(data, season):
    payload = json.loads(data)
    start_year = int(season[:4])
    if payload["name"] != f"English Premier League {season.replace('-', '/')}":
        raise ValueError(f"{season}: unexpected competition name")
    records = payload["matches"]
    if not isinstance(records, list):
        raise ValueError(f"{season}: expected a fixture list")
    names, fixtures, seen = {}, [], set()
    home_counts, away_counts = Counter(), Counter()
    quality = dict(raw_records=len(records), duplicate_fixtures=0, missing_full_time=0,
                   invalid_full_time=0, scored_fixtures=0, missing_half_time=0,
                   flat_score_records=0, nested_score_records=0)
    for number, match in enumerate(records, 1):
        raw_date, raw_home, raw_away = match["date"], match["team1"], match["team2"]
        day = date.fromisoformat(raw_date)
        if not date(start_year, 7, 1) <= day < date(start_year + 1, 7, 1):
            raise ValueError(f"{season} record {number}: date outside season")
        home, away = team_id(raw_home), team_id(raw_away)
        if home == away:
            raise ValueError(f"{season} record {number}: identical team IDs")
        names.update({raw_home: home, raw_away: away})
        pair = (home, away)
        if pair in seen:
            quality["duplicate_fixtures"] += 1
            continue
        seen.add(pair)
        score = match.get("score")
        status, hg, ag = full_time(score)
        quality[{"complete": "scored_fixtures", "missing": "missing_full_time",
                 "invalid": "invalid_full_time"}[status]] += 1
        quality["missing_half_time"] += not isinstance(score, dict) or score.get("ht") is None
        quality["flat_score_records"] += isinstance(score, list)
        quality["nested_score_records"] += isinstance(score, dict)
        match_id = hashlib.sha256(f"openfootball:en.1:{season}:{home}:{away}".encode()).hexdigest()
        fixtures.append((match_id, season, number, raw_date, match.get("time"), day.isoformat(),
                         raw_home, raw_away, home, away, hg, ag, status,
                         json.dumps(match, ensure_ascii=False)))
        home_counts[home] += 1
        away_counts[away] += 1

    teams = set(names.values())
    expected = len(teams) * (len(teams) - 1)
    quality.update(teams=len(teams), expected_round_robin=expected, imported_fixtures=len(fixtures),
                   complete_round_robin=all(home_counts[t] == away_counts[t] == len(teams) - 1 for t in teams)
                   and len(fixtures) == expected)
    return names, fixtures, quality


def import_database(raw_dir, database, audit_path):
    prepared = []
    for season, expected_hash in HASHES.items():
        relative = f"{season}/en.1.json"
        data = (raw_dir / relative).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != expected_hash:
            raise ValueError(f"{relative}: SHA-256 differs from the pinned version")
        names, fixtures, quality = parse_season(data, season)
        quality.update(url=f"{REPOSITORY}/blob/{COMMIT}/{relative}", git_commit=COMMIT,
                       sha256=digest, bytes=len(data), license=LICENSE)
        prepared.append((season, names, fixtures, quality))

    if audit_path.resolve() == database.resolve():
        raise ValueError("Database and quality report must have distinct paths")
    if audit_path.exists():
        raise FileExistsError(audit_path)
    database.touch(exist_ok=False)
    with closing(sqlite3.connect(database)) as conn:
        conn.executescript(SCHEMA)
        with conn:
            for season, names, fixtures, quality in prepared:
                conn.execute("INSERT INTO sources VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (season, quality["url"], COMMIT, quality["sha256"], quality["bytes"],
                              LICENSE, json.dumps(quality)))
                conn.executemany("INSERT INTO teams VALUES (?, ?) ON CONFLICT DO NOTHING",
                                 ((canonical, original) for original, canonical in sorted(names.items())))
                conn.executemany("INSERT INTO team_names VALUES (?, ?) ON CONFLICT DO NOTHING", names.items())
                conn.executemany("INSERT INTO fixtures VALUES (" + ", ".join(["?"] * 14) + ")", fixtures)
            integrity = conn.execute("PRAGMA integrity_check").fetchall()
            foreign_keys = conn.execute("PRAGMA foreign_key_check").fetchall()
            counts = dict(conn.execute("""
                SELECT 'sources', COUNT(*) FROM sources UNION ALL
                SELECT 'teams', COUNT(*) FROM teams UNION ALL
                SELECT 'team_names', COUNT(*) FROM team_names UNION ALL
                SELECT 'fixtures', COUNT(*) FROM fixtures UNION ALL
                SELECT 'scored_matches', COUNT(*) FROM scored_matches
            """))
            if integrity != [("ok",)] or foreign_keys:
                raise ValueError("SQLite integrity or foreign-key check failed")

    report = dict(repository=REPOSITORY, git_commit=COMMIT, license=LICENSE,
                  license_url=f"{REPOSITORY}/blob/{COMMIT}/LICENSE.md",
                  database_sha256=hashlib.sha256(database.read_bytes()).hexdigest(),
                  database_bytes=database.stat().st_size, integrity_check="ok", foreign_key_errors=0,
                  counts=counts, seasons={season: quality for season, _, _, quality in prepared})
    with audit_path.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--quality-report", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = import_database(args.raw_dir, args.database, args.quality_report)
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"OpenFootball import failed: {error}\n")
    print(json.dumps(report["counts"]))


if __name__ == "__main__":
    main()
