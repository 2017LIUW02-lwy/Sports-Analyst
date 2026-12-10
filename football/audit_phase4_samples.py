"""Reconcile archived football comparison cohorts by fixture, without pooling metrics."""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
from pathlib import Path

from backtest_openfootball import load_matches, write_json
import backtest_penaltyblog as pb
from backtest_phase4_coverage import HISTORICAL_DB_SHA256
from phase4_data import load_extended

PREDICTORS = {"elo", "rolling_frequency", *pb.MODEL_NAMES}


def common_predictions(path, phase3=False):
    by_season = defaultdict(lambda: defaultdict(set))
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if phase3 and row["phase"] != "test":
                continue
            name = row["predictor"]
            if name not in PREDICTORS:
                raise ValueError(f"Unexpected predictor: {name}")
            ids = by_season[row["season"]][name]
            if row["match_id"] in ids:
                raise ValueError("Duplicate match ID in one model and test season")
            ids.add(row["match_id"])
    result = {}
    for season, by_model in by_season.items():
        if set(by_model) != PREDICTORS or any(ids != by_model["elo"] for ids in by_model.values()):
            raise ValueError(f"Different predictor coverage: {season}")
        result[season] = by_model["elo"]
    return result


def extended_elo_ids(path):
    result = defaultdict(set)
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["cohort"] == "extended" and row["method"] == "elo":
                if min(int(row["home_history"]), int(row["away_history"])) >= pb.MIN_APPEARANCES:
                    ids = result[row["season"]]
                    if row["match_id"] in ids:
                        raise ValueError("Duplicate qualifying Elo fixture")
                    ids.add(row["match_id"])
    return dict(result)


def history_counts(matches, season):
    index = {m.match_id: m for m in matches}
    counts = {}
    for day in pb.schedule(matches, season):
        appearances = Counter(t for m in day.history for t in (m.home, m.away))
        ids = [m.match_id for m in day.fixtures] + [e["match_id"] for e in day.excluded]
        counts.update({mid: dict(matches=len(day.history), home=appearances[index[mid].home],
                                away=appearances[index[mid].away]) for mid in ids})
    return counts


def reconcile(original, earlier, wide_ids, original_rows, wide_rows):
    if original.keys() & earlier.keys() or set(wide_ids) != set(original) | set(earlier):
        raise ValueError("Unexpected season overlap or missing test seasons")
    wide_lookup = {m.match_id: m for m in wide_rows}
    recent_lookup = {m.match_id: m for m in original_rows}
    counts, added, removed = {}, [], []
    for season in sorted(wide_ids):
        phase_tests = original.get(season, earlier.get(season))
        counts[season] = dict(archived_models=len(phase_tests), extended_elo_at_10=len(wide_ids[season]))
        difference = wide_ids[season] - phase_tests
        lost = phase_tests - wide_ids[season]
        removed.extend(dict(season=season, match_id=mid) for mid in sorted(lost))
        if difference:
            old = history_counts(original_rows, season)
            new = history_counts(wide_rows, season)
            for mid in sorted(difference, key=lambda key: (wide_lookup[key].day, key)):
                match = wide_lookup[mid]
                archived = recent_lookup.get(mid)
                if archived is None or (archived.day, archived.home, archived.away, archived.result) != (
                        match.day, match.home, match.away, match.result):
                    raise ValueError("Unexpected fixture or outcome mismatch")
                prior, expanded = old[mid], new[mid]
                if (min(prior["matches"], expanded["matches"]) < pb.MIN_MATCHES
                        or min(prior["home"], prior["away"]) >= pb.MIN_APPEARANCES
                        or min(expanded["home"], expanded["away"]) < pb.MIN_APPEARANCES):
                    raise ValueError("Delta is not explained by the training-coverage threshold")
                added.append(dict(match_id=mid, season=season, date=str(match.day), home=match.home,
                                  away=match.away, original_history=prior, expanded_history=expanded))
    return dict(by_season=counts, original_three=sum(map(len, original.values())),
                earlier_eight=sum(map(len, earlier.values())), model_archive_union=sum(
                    c["archived_models"] for c in counts.values()),
                extended_elo=sum(map(len, wide_ids.values())), delta_added=added, delta_removed=removed,
                metrics_pooled=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database", "json-repository", "companion-repository", "phase3-predictions",
                 "extended-predictions", "coverage-predictions", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    if hashlib.sha256(args.database.read_bytes()).hexdigest() != HISTORICAL_DB_SHA256:
        parser.error("Original OpenFootball database SHA-256 mismatch")
    sources, quality = load_extended(args.json_repository, args.companion_repository)
    baseline, _ = load_matches(args.database)
    extended_rows = [match for season in sources[1].values() for match in season]
    report = reconcile(common_predictions(args.phase3_predictions, phase3=True),
                       common_predictions(args.extended_predictions),
                       extended_elo_ids(args.coverage_predictions), baseline, extended_rows)
    report.update(source_commit=quality["json_commit"], baseline_database_sha256=HISTORICAL_DB_SHA256,
                  input_sha256={key: hashlib.sha256(getattr(args, key).read_bytes()).hexdigest()
                                for key in ("phase3_predictions", "extended_predictions", "coverage_predictions")})
    write_json(args.output, report)


if __name__ == "__main__":
    main()
