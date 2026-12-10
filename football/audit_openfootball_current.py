"""Inventory current OpenFootball fixtures without admitting them to training."""

import argparse
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
import re

from backtest_openfootball import write_json
from import_openfootball import REPOSITORY, full_time

SCORE_LINE = re.compile(r"^\s+(?:\d\d:\d\d\s+)?(.+?)\s+v\s+(.+?)\s+(\d+)-(\d+)(?:\s+\(.+\))?\s*$")


def companion_scores(text):
    scores = {}
    for line in text.splitlines():
        row = SCORE_LINE.fullmatch(line)
        if row:
            home, away, hg, ag = row.groups()
            key = (home.strip(), away.strip())
            if key in scores:
                raise ValueError(f"Duplicate companion fixture: {key}")
            scores[key] = [int(hg), int(ag)]
    return scores


def audit(payload, as_of, companion):
    counts = Counter()
    missing_past, flat_zero, mismatches = [], [], []
    dates_with_scores = []
    for item in payload["matches"]:
        day = date.fromisoformat(item["date"])
        raw_score = item.get("score")
        status, home, away = full_time(raw_score)
        pair = (item["team1"], item["team2"])
        corroborating = companion.get(pair)
        entry = dict(date=str(day), time=item.get("time"), home=pair[0], away=pair[1],
                     round=item.get("round"), companion_ft=corroborating)
        counts[f"score_{status}"] += 1
        if status == "complete":
            dates_with_scores.append(day)
            if corroborating is not None:
                counts["complete_agrees_with_companion"] += corroborating == [home, away]
                if corroborating != [home, away]:
                    mismatches.append(dict(entry, json_ft=[home, away]))
            if raw_score == [0, 0]:
                flat_zero.append(dict(entry, corroborated_by_companion=corroborating == [0, 0],
                                      independently_verified=False))
        if status == "missing":
            if day < as_of:
                missing_past.append(entry)
                counts["missing_past_found_in_companion"] += corroborating is not None
            elif day == as_of:
                counts["missing_today_time_unverified"] += 1
            else:
                counts["scheduled_future_without_score"] += 1
        if day > as_of and status == "complete":
            counts["future_with_score"] += 1
    return dict(as_of=str(as_of), records=len(payload["matches"]), counts=dict(counts),
                last_date_with_score=str(max(dates_with_scores)) if dates_with_scores else None,
                missing_past_count=len(missing_past), missing_past=missing_past,
                flat_zero_zero=flat_zero, score_disagreements_with_companion=mismatches,
                admitted_to_training=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--json-commit", required=True)
    parser.add_argument("--companion", type=Path, required=True)
    parser.add_argument("--companion-commit", required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw, companion = args.fixtures.read_bytes(), args.companion.read_bytes()
    payload = json.loads(raw)
    if payload["name"] != "English Premier League 2026/27":
        parser.error("Expected OpenFootball EPL 2026/27")
    report = audit(payload, args.as_of, companion_scores(companion.decode("utf-8")))
    report.update(source_url=f"{REPOSITORY}/blob/{args.json_commit}/2026-27/en.1.json",
                  source_commit=args.json_commit, source_sha256=hashlib.sha256(raw).hexdigest(),
                  companion_url=f"https://github.com/openfootball/england/blob/{args.companion_commit}/2026-27/1-premierleague.txt",
                  companion_commit=args.companion_commit,
                  companion_sha256=hashlib.sha256(companion).hexdigest(),
                  companion_is_independent=False)
    write_json(args.output, report)


if __name__ == "__main__":
    main()
