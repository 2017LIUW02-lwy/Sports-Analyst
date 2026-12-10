"""Import verified Football-Data.co.uk CSVs staged by Google Drive text fetch."""

import argparse
from collections import Counter
from contextlib import closing
import csv
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3


CORE = ("Div", "Date", "Time", "HomeTeam", "AwayTeam", "FTHG", "FTAG", "FTR")
STATS = set("HTHG HTAG HTR Referee HS AS HST AST HF AF HC AC HY AY HR AR".split())
SCHEMA = """
CREATE TABLE source_files (
    drive_file_id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    drive_url TEXT NOT NULL,
    verification_report TEXT NOT NULL,
    filename TEXT NOT NULL,
    sha256 TEXT NOT NULL UNIQUE CHECK (length(sha256) = 64),
    byte_count INTEGER NOT NULL CHECK (byte_count > 0),
    league TEXT NOT NULL,
    season TEXT NOT NULL,
    match_count INTEGER NOT NULL CHECK (match_count > 0),
    UNIQUE (league, season)
) STRICT;
CREATE TABLE source_fields (
    drive_file_id TEXT NOT NULL REFERENCES source_files,
    ordinal INTEGER NOT NULL CHECK (ordinal > 0),
    name TEXT NOT NULL,
    category TEXT NOT NULL CHECK (category IN ('core', 'match_stat', 'betting_market')),
    PRIMARY KEY (drive_file_id, ordinal),
    UNIQUE (drive_file_id, name)
) STRICT;
CREATE TABLE matches (
    match_id TEXT PRIMARY KEY,
    league TEXT NOT NULL,
    season TEXT NOT NULL,
    source_date TEXT NOT NULL,
    source_time TEXT NOT NULL,
    match_date TEXT NOT NULL,
    home_team TEXT NOT NULL,
    away_team TEXT NOT NULL CHECK (away_team <> home_team),
    home_goals INTEGER NOT NULL CHECK (home_goals >= 0),
    away_goals INTEGER NOT NULL CHECK (away_goals >= 0),
    result TEXT NOT NULL CHECK (result = CASE
        WHEN home_goals > away_goals THEN 'H'
        WHEN home_goals < away_goals THEN 'A'
        ELSE 'D' END),
    drive_file_id TEXT NOT NULL REFERENCES source_files,
    source_record INTEGER NOT NULL CHECK (source_record > 0),
    raw_values TEXT NOT NULL CHECK (json_valid(raw_values) AND json_type(raw_values) = 'array'),
    UNIQUE (league, season, home_team, away_team),
    UNIQUE (drive_file_id, source_record)
) STRICT;
CREATE VIEW match_fields AS
SELECT m.match_id, m.league, m.season, m.drive_file_id, m.source_record,
       f.ordinal, f.name, f.category, v.value AS raw_value
FROM matches AS m
JOIN json_each(m.raw_values) AS v
JOIN source_fields AS f
  ON f.drive_file_id = m.drive_file_id AND f.ordinal = v.key + 1;
CREATE VIEW match_statistics AS
SELECT * FROM match_fields WHERE category = 'match_stat';
CREATE VIEW match_betting_markets AS
SELECT * FROM match_fields WHERE category = 'betting_market';
PRAGMA user_version = 1;
"""


def prepare(path, source, manifest):
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != source["sha256"] or len(data) != source["bytes"]:
        raise ValueError(f"{path.name}: size or SHA-256 differs from manifest")

    league, season = source["league"], source["season"]
    if league != "E0" or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", season):
        raise ValueError(f"{path.name}: expected an E0 source with a YYYY-YY season")
    start_year = int(season[:4])
    if int(season[5:]) != (start_year + 1) % 100:
        raise ValueError(f"{path.name}: invalid season")
    file_id = source["drive_file_id"]
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    header = next(reader, [])
    if (len(header) != source["columns"] or len(set(header)) != len(header)
            or not all(header) or not set(CORE).issubset(header)):
        raise ValueError(f"{path.name}: invalid or unexpected header")

    fields = []
    for ordinal, name in enumerate(header, 1):
        category = "core" if name in CORE else "match_stat" if name in STATS else "betting_market"
        fields.append((file_id, ordinal, name, category))

    records, fixtures = [], set()
    blanks = Counter()
    empty_records = 0
    for number, row in enumerate(reader, 1):
        if not row or not any(row):
            empty_records += 1
            continue
        if len(row) != len(header):
            raise ValueError(f"{path.name} record {number}: unexpected column count")
        values = dict(zip(header, row))
        try:
            div, date, time, home, away, hg, ag, result = (values[key] for key in CORE)
            parsed_date = datetime.strptime(date, "%d/%m/%Y").date()
            if not datetime(start_year, 7, 1).date() <= parsed_date < datetime(start_year + 1, 7, 1).date():
                raise ValueError("date outside season")
            if time:
                datetime.strptime(time, "%H:%M")
            if div != league or not home.strip() or not away.strip() or home.strip().casefold() == away.strip().casefold():
                raise ValueError("invalid league or teams")
            if not all(re.fullmatch(r"[0-9]+", goals) for goals in (hg, ag)):
                raise ValueError("invalid full-time score")
            home_goals, away_goals = int(hg), int(ag)
            if result != ("H" if home_goals > away_goals else "A" if home_goals < away_goals else "D"):
                raise ValueError("result conflicts with full-time score")
            identity = (league, season, home.strip().casefold(), away.strip().casefold())
            if identity in fixtures:
                raise ValueError("duplicate ordered fixture")
            fixtures.add(identity)
        except ValueError as error:
            raise ValueError(f"{path.name} record {number}: {error}") from error

        match_id = hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode("utf-8")).hexdigest()
        records.append((match_id, league, season, date, time, parsed_date.isoformat(),
                        home, away, home_goals, away_goals, result, file_id, number,
                        json.dumps(row, ensure_ascii=False)))
        blanks.update(name for name, value in values.items() if value == "")

    if len(records) != source["rows"]:
        raise ValueError(f"{path.name}: unexpected match count {len(records)}")
    metadata = (file_id, manifest["provider"], source["drive_url"], manifest["verification_report"],
                path.name, digest, len(data), league, season, len(records))
    quality = dict(source, sha256_verified=True, matched_rows=len(records),
                   empty_records_skipped=empty_records, blank_cells_by_field=dict(blanks),
                   field_categories=dict(Counter(field[3] for field in fields)),
                   duplicate_fixtures=0, invalid_scores=0, inconsistent_results=0,
                   invalid_team_pairs=0, invalid_dates_or_times=0)
    return metadata, fields, records, quality


def import_sources(database, prepared):
    with closing(sqlite3.connect(database)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        # Serialize initialization and imports through the same write transaction.
        db.execute("BEGIN IMMEDIATE")
        with db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                if db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                    raise ValueError("database has an unrelated or unversioned schema")
                for statement in SCHEMA.strip().rstrip(";").split(";"):
                    db.execute(statement)
            elif version != 1:
                raise ValueError(f"unsupported database schema version {version}")

            for metadata, fields, records, quality in prepared:
                file_id = metadata[0]
                existing = db.execute("SELECT * FROM source_files WHERE drive_file_id = ?", (file_id,)).fetchone()
                if existing is None:
                    db.execute("INSERT INTO source_files VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", metadata)
                    db.executemany("INSERT INTO source_fields VALUES (?, ?, ?, ?)", fields)
                    db.executemany("INSERT INTO matches VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", records)
                elif existing != metadata:
                    raise ValueError(f"{metadata[4]}: source metadata changed")

                saved_fields = db.execute(
                    "SELECT * FROM source_fields WHERE drive_file_id = ? ORDER BY ordinal", (file_id,)
                ).fetchall()
                saved_records = db.execute(
                    "SELECT * FROM matches WHERE drive_file_id = ? ORDER BY source_record", (file_id,)
                ).fetchall()
                if saved_fields != fields or saved_records != records:
                    raise ValueError(f"{metadata[4]}: stored fields or matches differ from verified source")
                quality["status"] = "already_imported" if existing else "imported"

            integrity = db.execute("PRAGMA integrity_check").fetchall()
            foreign_key_errors = db.execute("PRAGMA foreign_key_check").fetchall()
            if integrity != [("ok",)] or foreign_key_errors:
                raise ValueError(f"database integrity failed: {integrity}, {foreign_key_errors}")
            counts = dict(db.execute("""
                SELECT s.season, COUNT(m.match_id)
                FROM source_files AS s JOIN matches AS m USING (drive_file_id)
                GROUP BY s.season ORDER BY s.season
            """))
            return {"integrity_check": "ok", "foreign_key_violations": 0,
                    "matches_by_season": counts, "database_matches": sum(counts.values()),
                    "sources": [item[3] for item in prepared]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--csv-dir", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        sources = manifest["files"]
        if not isinstance(sources, list) or not sources:
            raise ValueError("manifest must list at least one source")
        filenames = [source["filename"] for source in sources]
        if any(Path(name).name != name or not name.endswith(".csv") for name in filenames):
            raise ValueError("manifest filenames must be plain CSV filenames")
        if len(set(filenames)) != len(sources):
            raise ValueError("manifest contains duplicate filenames")
        if len({source["drive_file_id"] for source in sources}) != len(sources):
            raise ValueError("manifest contains duplicate Drive file IDs")
        prepared = [prepare(args.csv_dir / source["filename"], source, manifest)
                    for source in sources]
        report = import_sources(args.database, prepared)
    except (OSError, ValueError, KeyError, TypeError, csv.Error, sqlite3.Error) as error:
        parser.exit(1, f"Import failed: {error}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
