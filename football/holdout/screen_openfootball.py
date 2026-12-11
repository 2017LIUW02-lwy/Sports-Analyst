"""Screen a CC0 fixture snapshot without promoting it to verified holdout status."""

import argparse
from datetime import date
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from import_openfootball import full_time, team_id
from holdout.registry import fixture_id, sha, utc


def screen(payload, season, freeze, captured):
    if payload["name"] != f"English Premier League {season.replace('-', '/')}":
        raise ValueError("Unexpected competition or season")
    if captured < freeze:
        raise ValueError("Candidate capture predates the protocol freeze")
    total, past_missing, past_scored, unverified_same_day = 0, 0, 0, 0
    ids, candidates = set(), []
    for row in payload["matches"]:
        total += 1
        day = date.fromisoformat(row["date"])
        mid = fixture_id(season, team_id(row["team1"]), team_id(row["team2"]))
        if mid in ids:
            raise ValueError("Duplicate fixture in candidate source")
        ids.add(mid)
        state, _, _ = full_time(row.get("score"))
        if state == "invalid":
            raise ValueError("Invalid source score")
        if day < freeze.date():
            past_missing += state == "missing"
            past_scored += state == "complete"
        elif day == freeze.date():
            unverified_same_day += 1
        elif state == "missing":
            candidates.append(dict(match_id=mid, season=season, source_date=row["date"],
                                   source_time=row.get("time"), source_timezone=None, kickoff_utc=None,
                                   home=row["team1"], away=row["team2"], status="unverified_candidate"))
        else:
            raise ValueError("Future source row contains an already completed score")
    return dict(total_source_rows=total, past_missing_excluded=past_missing, past_scored_excluded=past_scored,
                same_day_unverified_excluded=unverified_same_day, verified_for_enrolment=0,
                candidates=sorted(candidates, key=lambda r: (r["source_date"], r["source_time"] or "", r["match_id"])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--captured-utc", required=True)
    parser.add_argument("--freeze-utc", required=True)
    parser.add_argument("--season", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw = args.source.read_bytes()
    result = screen(json.loads(raw), args.season, utc(args.freeze_utc), utc(args.captured_utc))
    result.update(source_url=f"https://github.com/openfootball/football.json/blob/{args.source_commit}/{args.season}/en.1.json",
                  source_commit=args.source_commit, source_sha256=sha(raw), source_license="CC0-1.0",
                  captured_utc=args.captured_utc, frozen_at_utc=args.freeze_utc,
                  limitations=["no verified fixture state", "no row-level timezone guarantee",
                               "provisional schedule cannot certify continuity"])
    root = Path(__file__).resolve().parents[2]
    if args.output.resolve().is_relative_to(root):
        parser.error("Keep source snapshots and candidate exports outside the repository")
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False, allow_nan=False)


if __name__ == "__main__":
    main()
