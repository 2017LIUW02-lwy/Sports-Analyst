"""Evaluate sparse-team forecasts and exclusive fallback routing without odds."""

import argparse
from collections import Counter
import csv
from dataclasses import dataclass
import hashlib
from itertools import product
from pathlib import Path

import backtest_penaltyblog as pb
from backtest_openfootball import complete_metrics, elo_distribution, elo_ratings, load_matches, write_json
from backtest_rolling_origin import paired_bootstrap, search_elo, split_validation
from phase4_data import SEASONS, load_extended

THRESHOLDS = (0, 3, 5, 10)
ORIGINAL = (("2022-23", "2023-24"), ("2023-24", "2024-25"), ("2024-25", "2025-26"))
EXTENDED = tuple(zip(SEASONS[4:15], SEASONS[5:16]))
HISTORICAL_DB_SHA256 = "929500c94fbc2642b7c793d9aff3257ab2aca7e0efd1a31560331483e0c6aac7"
PRIORS = (("league", 0, 0, 5), ("league", 0, 0, 10),
          *tuple(("promotion", offset, 0, strength) for offset, strength in product((70, 120, 170), (5, 10))),
          *tuple(("championship", offset, scale, strength)
                 for offset, scale, strength in product((70, 120, 170), (0.25, 0.5), (5, 10))))


@dataclass(frozen=True)
class DailyStrength:
    day: object
    fixtures: tuple
    ratings: dict
    appearances: Counter
    frequency: tuple


def scheduled_with_sparse(matches, season, elo):
    match_by_id = {m.match_id: m for m in matches}
    result = []
    for day in pb.schedule(matches, season):
        if len(day.history) < pb.MIN_MATCHES:
            continue
        fixtures = tuple(day.fixtures + [match_by_id[s["match_id"]] for s in day.excluded])
        counts = Counter(team for m in day.history for team in (m.home, m.away))
        results = Counter(m.result for m in day.history)
        frequency = pb.validated_probabilities(results[x] / len(day.history) for x in pb.OUTCOMES)
        result.append(DailyStrength(day.day, fixtures, elo_ratings(day.history, *elo), counts, frequency))
    return result


def prior_inputs(by_league, season):
    previous = SEASONS[SEASONS.index(season) - 1]
    epl, championship = by_league[1][previous], by_league[2][previous]
    first_day = min(m.day for m in by_league[1][season])
    if max(m.day for m in (*epl, *championship)) >= first_day:
        raise ValueError(f"Previous-season evidence overlaps forecasts: {season}")
    premier_teams = {team for m in epl for team in (m.home, m.away)}
    ratings = elo_ratings(championship, 20, 50, 0.6)
    return {team: rating for team, rating in ratings.items() if team not in premier_teams}


def strength_with_prior(rating, appearances, championship_rating, specification):
    if specification is None or appearances >= 10:
        return rating
    _, penalty, scale, weight = specification
    anchor = 1500.0
    if championship_rating is not None:
        anchor += -penalty + scale * (championship_rating - 1500.0)
    return (appearances * rating + weight * anchor) / (appearances + weight)


def minimum_appearances(day, match):
    return min(day.appearances[match.home], day.appearances[match.away])


def predictions(days, config, promoted, elo, sparse_only=False):
    result = {}
    for day in days:
        for match in day.fixtures:
            if sparse_only and minimum_appearances(day, match) >= 10:
                continue
            if config == "frequency":
                result[match.match_id] = day.frequency
                continue
            values = [strength_with_prior(day.ratings.get(team, 1500.0), day.appearances[team],
                                          promoted.get(team), None if config == "elo" else config)
                      for team in (match.home, match.away)]
            result[match.match_id] = pb.validated_probabilities(elo_distribution(*values, elo[1], elo[2]))
    return result


def select_fallback(days, promoted, elo):
    sparse = [m for day in days for m in day.fixtures if minimum_appearances(day, m) < 10]
    options = {"frequency": ["frequency"], "elo": ["elo"]}
    for configuration in PRIORS:
        options.setdefault(configuration[0], []).append(configuration)
    selected, trials = {}, {}
    for family, configs in options.items():
        evaluations = [dict(config=config, metrics=complete_metrics(
            sparse, predictions(days, config, promoted, elo, sparse_only=True))) for config in configs]
        trials[family] = evaluations
        selected[family] = min(evaluations, key=lambda row: row["metrics"].get("log_loss", float("inf")))["config"]
    winner = min(selected, key=lambda family: next(
        e["metrics"].get("log_loss", float("inf")) for e in trials[family] if e["config"] == selected[family]))
    return winner, selected, trials, len(sparse)


def previous_predictions(path, matches):
    by_id = {m.match_id: m for m in matches}
    grouped = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["phase"] != "test" or row["predictor"] not in pb.MODEL_NAMES:
                continue
            match_id = row["match_id"]
            match = by_id[match_id]
            if (row["season"], row["actual"], row["cutoff_exclusive"]) != (
                    match.season, match.result, str(match.day)):
                raise ValueError("Phase 3 prediction key differs from the original database")
            rows = grouped.setdefault(match.season, {}).setdefault(row["predictor"], {})
            if match_id in rows:
                raise ValueError("Duplicate Phase 3 prediction")
            rows[match_id] = pb.validated_probabilities(row[f"raw_{outcome}"] for outcome in "hda")
    return grouped


def route_exclusive(model, fallback, missing_ids):
    if set(model) & missing_ids or not missing_ids <= fallback.keys():
        raise ValueError("Fallback routing set is inconsistent")
    return {**model, **{key: fallback[key] for key in missing_ids}}


def run_cohort(matches, folds, leagues, writer, cohort, old_results=None):
    output, pooled, pooled_sparse = {}, {}, {}
    all_matches, all_sparse = [], []
    threshold_total = Counter()
    for validation_season, test_season in folds:
        selection, _ = split_validation(pb.schedule(matches, validation_season))
        _, elo, _ = search_elo(selection)
        selection_last = selection[-1].day
        validation = [day for day in scheduled_with_sparse(matches, validation_season, elo)
                      if day.day <= selection_last]
        test = scheduled_with_sparse(matches, test_season, elo)
        earlier_prior, test_prior = (prior_inputs(leagues, season) for season in (validation_season, test_season))
        winner, options, trials, selection_n = select_fallback(validation, earlier_prior, elo)
        test_matches = [match for day in test for match in day.fixtures]
        test_sparse = [match for day in test for match in day.fixtures if minimum_appearances(day, match) < 10]
        sparse_ids = {m.match_id for m in test_sparse}
        forecasts = {name: predictions(test, config, test_prior, elo) for name, config in options.items()}
        thresholds = {}
        for threshold in THRESHOLDS:
            kept = [m for day in test for m in day.fixtures if minimum_appearances(day, m) >= threshold]
            thresholds[threshold] = dict(metrics=complete_metrics(kept, forecasts["elo"]),
                                         excluded=len(test_matches) - len(kept),
                                         added_vs_10=complete_metrics([m for m in kept if m.match_id in sparse_ids],
                                                                      forecasts["elo"]),
                                         goal_model_safe_count=len(test_matches) - len(test_sparse))
            threshold_total[threshold] += len(kept)
        if old_results is not None:
            source = old_results[test_season]
            eligible_ids = {m.match_id for m in test_matches} - sparse_ids
            if any(set(source[name]) != eligible_ids for name in pb.MODEL_NAMES):
                raise ValueError("Phase 3 predictions do not exactly match threshold 10")
            for name in pb.MODEL_NAMES:
                forecasts[name + "_routed"] = route_exclusive(source[name], forecasts[winner], sparse_ids)
        established = {key: p for key, p in forecasts["elo"].items() if key not in sparse_ids}
        forecasts["selected_fallback"] = route_exclusive(established, forecasts[winner], sparse_ids)
        for day in test:
            for match in day.fixtures:
                is_sparse = match.match_id in sparse_ids
                for name, probability in forecasts.items():
                    path = name
                    if name.endswith("_routed"):
                        path = winner if is_sparse else "original_model"
                    elif name == "selected_fallback":
                        path = winner if is_sparse else "elo"
                    writer.writerow((cohort, test_season, match.match_id, day.day, match.result,
                                     day.appearances[match.home], day.appearances[match.away],
                                     "low_sample" if is_sparse else "regular", name, path,
                                     *probability[match.match_id]))
        for name, forecast in forecasts.items():
            pooled.setdefault(name, {}).update(forecast)
            pooled_sparse.setdefault(name, {}).update({key: forecast[key] for key in sparse_ids})
        all_matches.extend(test_matches)
        all_sparse.extend(test_sparse)
        output[test_season] = dict(qualified_history=len(test_matches), sparse_fixtures=len(test_sparse),
                                   selection_sparse=selection_n, winner_from_validation=winner,
                                   chosen_parameters=options, elo=elo, validation_candidates=trials,
                                   thresholds=thresholds, full={name: complete_metrics(test_matches, p)
                                                               for name, p in forecasts.items()},
                                   sparse={name: complete_metrics(test_sparse, p) for name, p in forecasts.items()})
        print(f"{cohort} {test_season}: {len(test_matches)} matches, {len(test_sparse)} sparse, validation winner={winner}",
              flush=True)
    return dict(seasons=output, pooled_counts=dict(total=len(all_matches), sparse=len(all_sparse)),
                thresholds=dict(threshold_total),
                pooled_full={name: complete_metrics(all_matches, p) for name, p in pooled.items()},
                pooled_sparse={name: complete_metrics(all_sparse, p) for name, p in pooled_sparse.items()},
                sparse_paired={name: {b: paired_bootstrap(all_sparse, p, pooled_sparse[b])
                                      for b in ("elo", "frequency") if name != b}
                               for name, p in pooled_sparse.items() if not name.endswith("_routed")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json-repository", type=Path, required=True)
    parser.add_argument("--companion-repository", type=Path, required=True)
    parser.add_argument("--baseline-db", type=Path, required=True)
    parser.add_argument("--phase3-predictions", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Private results must be outside the repository")
    digest = hashlib.sha256(args.baseline_db.read_bytes()).hexdigest()
    if digest != HISTORICAL_DB_SHA256:
        parser.error("Original OpenFootball database SHA-256 mismatch")
    leagues, _ = load_extended(args.json_repository, args.companion_repository)
    baseline, _ = load_matches(args.baseline_db)
    wide = [m for season in SEASONS for m in leagues[1][season]]
    original_predictions = previous_predictions(args.phase3_predictions, baseline)
    args.output.mkdir(mode=0o700)
    with (args.output / "coverage-predictions.csv").open("x", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("cohort", "season", "match_id", "prediction_date", "actual", "home_history",
                         "away_history", "confidence_flag", "method", "route", "p_h", "p_d", "p_a"))
        report = dict(original_baseline_sha256=digest,
                      phase3_predictions_sha256=hashlib.sha256(args.phase3_predictions.read_bytes()).hexdigest(),
                      original=run_cohort(baseline, ORIGINAL, leagues, writer, "original", original_predictions),
                      extended=run_cohort(wide, EXTENDED, leagues, writer, "extended"))
    write_json(args.output / "coverage-report.json", report)


if __name__ == "__main__":
    main()
