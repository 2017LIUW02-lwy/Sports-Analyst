"""Evaluate Penaltyblog models on strictly earlier match dates."""

import argparse
from bisect import bisect_left
from collections import Counter
from contextlib import closing
import csv
from dataclasses import dataclass
from datetime import date, timedelta
import hashlib
from importlib.metadata import version
import json
import math
from pathlib import Path
import sqlite3
import subprocess
import sys

OUTCOMES = ("H", "D", "A")
MODEL_NAMES = ("PoissonGoalsModel", "DixonColesGoalModel", "BivariatePoissonGoalModel")
BASELINES = {
    "rolling_frequency": "Unweighted H/D/A frequencies in the same training window",
    "average_odds": "AvgH/AvgD/AvgA proportional de-vig; quote timestamps unavailable",
    "closing_odds": "AvgCH/AvgCD/AvgCA proportional de-vig; later market reference",
}
XI_GRID = (0.0, 0.00095, 0.00190, 0.00385)
WINDOW = 1095
MIN_MATCHES = 200
MIN_APPEARANCES = 10
SPLITS = {"validation": "2024-25", "test": "2025-26"}
ALL_SEASONS = {"2021-22", "2022-23", "2023-24", *SPLITS.values()}


@dataclass(frozen=True)
class Match:
    match_id: str
    season: str
    day: date
    source_date: str
    source_time: str
    home: str
    away: str
    hg: int
    ag: int
    result: str
    odds: tuple | None = None
    closing: tuple | None = None


@dataclass
class ForecastDay:
    day: date
    history: list
    fixtures: list
    excluded: list


def validated_probabilities(values):
    probabilities = tuple(float(value) for value in values)
    if (len(probabilities) != 3 or any(not math.isfinite(p) or p < 0 for p in probabilities)
            or not math.isclose(sum(probabilities), 1.0, rel_tol=0, abs_tol=1e-9)):
        raise ValueError(f"Invalid H/D/A probabilities: {probabilities}")
    return probabilities


def market_probabilities(row, names):
    try:
        odds = [float(row[name]) for name in names]
    except (KeyError, TypeError, ValueError):
        return None
    if any(not math.isfinite(o) or o <= 1 for o in odds):
        return None
    inverse = [1 / o for o in odds]
    return validated_probabilities(v / sum(inverse) for v in inverse)


def load_matches(database):
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        headers = {}
        for file_id, name in db.execute("SELECT drive_file_id, name FROM source_fields ORDER BY ordinal"):
            headers.setdefault(file_id, []).append(name)
        sources = dict(db.execute("SELECT season, sha256 FROM source_files"))
        matches = []
        for row in db.execute("""
            SELECT match_id, season, match_date, source_date, source_time, home_team, away_team,
                   home_goals, away_goals, result, drive_file_id, raw_values
            FROM matches WHERE league = 'E0' ORDER BY match_date, match_id
        """):
            match_id, season, day, *details, file_id, raw_values = row
            raw = dict(zip(headers[file_id], json.loads(raw_values), strict=True))
            matches.append(Match(match_id, season, date.fromisoformat(day), *details,
                                 market_probabilities(raw, ("AvgH", "AvgD", "AvgA")),
                                 market_probabilities(raw, ("AvgCH", "AvgCD", "AvgCA"))))
    if Counter(m.season for m in matches) != Counter({season: 380 for season in ALL_SEASONS}):
        raise ValueError("Expected 380 E0 matches for each of the five registered seasons")
    return matches, sources


def schedule(matches, season):
    matches = sorted(matches, key=lambda m: (m.day, m.match_id))
    dates = [m.day for m in matches]
    by_day = {}
    for match in matches:
        if match.season == season:
            by_day.setdefault(match.day, []).append(match)
    days = []
    for day, fixtures in by_day.items():
        start = bisect_left(dates, day - timedelta(days=WINDOW))
        stop = bisect_left(dates, day)
        history = matches[start:stop]
        appearances = Counter(team for m in history for team in (m.home, m.away))
        eligible, excluded = [], []
        for match in fixtures:
            home, away = appearances[match.home], appearances[match.away]
            reasons = []
            if len(history) < MIN_MATCHES:
                reasons.append("insufficient_training_matches")
            if min(home, away) < MIN_APPEARANCES:
                reasons.append("insufficient_team_appearances")
            if reasons:
                excluded.append(dict(match_id=match.match_id, source_date=match.source_date,
                                     source_time=match.source_time, home=match.home, away=match.away,
                                     home_appearances=home, away_appearances=away, reasons=reasons))
            else:
                eligible.append(match)
        days.append(ForecastDay(day, history, eligible, excluded))
    return days


def day_audit(day):
    return dict(date=str(day.day), training_cutoff_exclusive=str(day.day),
                last_training_date=str(day.history[-1].day) if day.history else None,
                training_matches=len(day.history), eligible=len(day.fixtures),
                excluded=day.excluded)


def score(matches, probabilities):
    pairs = [(OUTCOMES.index(m.result), probabilities[m.match_id])
             for m in matches if m.match_id in probabilities]
    if not pairs:
        return {"predictions": 0}
    n = len(pairs)
    calibration = {}
    for outcome, label in enumerate(OUTCOMES):
        bins = [[] for _ in range(10)]
        for actual, p in pairs:
            probability = p[outcome]
            bins[min(int(10 * probability), 9)].append((probability, actual == outcome))
        reliability = []
        for index, values in enumerate(bins):
            if values:
                count = len(values)
                reliability.append(dict(bin=index, count=count, mean_probability=sum(p for p, _ in values) / count,
                                        observed_frequency=sum(is_actual for _, is_actual in values) / count))
        calibration[label] = dict(
            ece=sum(b["count"] * abs(b["mean_probability"] - b["observed_frequency"]) for b in reliability) / n,
            bins=reliability,
        )
    return dict(predictions=n,
                accuracy=sum(max(range(3), key=p.__getitem__) == actual for actual, p in pairs) / n,
                log_loss=-sum(math.log(max(p[actual], 1e-15)) for actual, p in pairs) / n,
                brier=sum(sum((p[k] - (k == actual)) ** 2 for k in range(3)) for actual, p in pairs) / n,
                calibration=calibration)


def baselines(days):
    output = {name: {} for name in BASELINES}
    for day in days:
        if not day.fixtures:
            continue
        counts = Counter(m.result for m in day.history)
        frequency = validated_probabilities(counts[result] / len(day.history) for result in OUTCOMES)
        for match in day.fixtures:
            output["rolling_frequency"][match.match_id] = frequency
            if match.odds is not None:
                output["average_odds"][match.match_id] = match.odds
            if match.closing is not None:
                output["closing_odds"][match.match_id] = match.closing
    return output


def fit_and_predict(days, model_class, weights_function, xi):
    predictions, failures = {}, []
    for day in days:
        if not day.fixtures:
            continue
        try:
            history = day.history
            weights = weights_function([m.day for m in history], xi=xi, base_date=day.day)
            model = model_class([m.hg for m in history], [m.ag for m in history],
                                [m.home for m in history], [m.away for m in history], weights=weights)
            model.fit()
        except Exception as error:
            failures.append(dict(date=str(day.day), operation="fit", affected_matches=len(day.fixtures),
                                 reason=f"{type(error).__name__}: {error}"))
            continue
        for match in day.fixtures:
            try:
                probabilities = model.predict(match.home, match.away).home_draw_away
                predictions[match.match_id] = validated_probabilities(probabilities)
            except Exception as error:
                failures.append(dict(date=str(day.day), match_id=match.match_id, operation="predict",
                                     affected_matches=1, reason=f"{type(error).__name__}: {error}"))
    return predictions, failures


def select_models(days, fixtures):
    from penaltyblog import models

    selected, validation_predictions, search = {}, {}, {}
    for name in MODEL_NAMES:
        candidates = []
        best = (math.inf, math.inf)
        for xi in XI_GRID:
            predictions, failures = fit_and_predict(days, getattr(models, name), models.dixon_coles_weights, xi)
            metrics = score(fixtures, predictions)
            complete = bool(fixtures) and len(predictions) == len(fixtures) and not failures
            candidates.append(dict(xi=xi, complete=complete, metrics=metrics, failures=failures))
            if complete and (metrics["log_loss"], xi) < best:
                best = (metrics["log_loss"], xi)
                selected[name] = xi
                validation_predictions[name] = predictions
        search[name] = candidates
    return selected, validation_predictions, search


def comparison(fixtures, forecasts):
    common_ids = set.intersection(*(set(predictions) for predictions in forecasts.values()))
    common = [match for match in fixtures if match.match_id in common_ids]
    return dict(common_matches=len(common),
                same_match_ids=all(set(predictions) == common_ids for predictions in forecasts.values()),
                metrics={name: score(common, predictions) for name, predictions in forecasts.items()})


def write_predictions(path, days_by_split, forecasts_by_split, selected):
    with path.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("split", "match_id", "date", "time", "predictor", "xi",
                         "cutoff_exclusive", "training_matches", "actual", "p_home", "p_draw", "p_away"))
        for split, forecasts in forecasts_by_split.items():
            for day in days_by_split[split]:
                for match in day.fixtures:
                    for name, predictions in forecasts.items():
                        if match.match_id in predictions:
                            writer.writerow((split, match.match_id, match.source_date, match.source_time, name,
                                             selected.get(name), day.day, len(day.history), match.result,
                                             *predictions[match.match_id]))


def backtest(matches, audit_only):
    days = {split: schedule(matches, season) for split, season in SPLITS.items()}
    fixtures = {split: [m for day in split_days for m in day.fixtures] for split, split_days in days.items()}
    forecasts = {split: baselines(split_days) for split, split_days in days.items()}
    selected, search, failures = {}, {}, {}
    if not audit_only:
        from penaltyblog import models

        selected, validation, search = select_models(days["validation"], fixtures["validation"])
        forecasts["validation"].update(validation)
        for name, xi in selected.items():
            forecasts["test"][name], failures[name] = fit_and_predict(
                days["test"], getattr(models, name), models.dixon_coles_weights, xi)

    splits = {}
    for split, split_days in days.items():
        excluded = [item for day in split_days for item in day.excluded]
        split_fixtures, split_forecasts = fixtures[split], forecasts[split]
        models_only = {name: split_forecasts.get(name, {}) for name in MODEL_NAMES}
        splits[split] = dict(
            season=SPLITS[split], raw_matches=len(split_fixtures) + len(excluded),
            eligible_matches=len(split_fixtures), excluded_matches=len(excluded),
            exclusions_by_reason=dict(Counter(reason for item in excluded for reason in item["reasons"])),
            daily_training=[day_audit(day) for day in split_days],
            individual_metrics={name: score(split_fixtures, p) for name, p in split_forecasts.items()},
            model_predictions={name: len(p) for name, p in models_only.items()},
            model_comparison=None if audit_only else comparison(split_fixtures, models_only),
            all_predictor_comparison=comparison(split_fixtures, split_forecasts if audit_only else
                                               {**split_forecasts, **models_only}),
        )
    return dict(mode="audit_only" if audit_only else "model_backtest",
                window_days=WINDOW, min_training_matches=MIN_MATCHES, min_team_appearances=MIN_APPEARANCES,
                xi_grid=XI_GRID, selected_xi=selected, baselines=BASELINES, splits=splits,
                test_failures=failures), days, forecasts, search


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory for private output")
    parser.add_argument("--audit-only", action="store_true", help="Eligibility and baseline checks without model fitting")
    args = parser.parse_args()
    if sys.version_info[:3] != (3, 12, 14) or version("penaltyblog") != "1.13.2":
        parser.error("Expected Python 3.12.14 and Penaltyblog 1.13.2")
    digest = hashlib.sha256(args.database.read_bytes()).hexdigest()
    if digest != args.expected_sha256:
        parser.error(f"Database SHA-256 mismatch: {digest}")
    root = Path(__file__).resolve().parents[1]
    if args.output_dir.resolve().is_relative_to(root):
        parser.error("Keep private output outside the repository")
    args.output_dir.mkdir(mode=0o700)
    matches, sources = load_matches(args.database)
    report, days, forecasts, search = backtest(matches, args.audit_only)
    report.update(database_sha256=digest, source_sha256_by_season=sources,
                  python=sys.version.split()[0], penaltyblog=version("penaltyblog"),
                  sqlite=sqlite3.sqlite_version, git_head=subprocess.check_output(
                      ["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip(),
                  script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    with (args.output_dir / "report.json").open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, allow_nan=False)
    if not args.audit_only:
        with (args.output_dir / "parameter-search.json").open("x", encoding="utf-8") as handle:
            json.dump(search, handle, indent=2, ensure_ascii=False, allow_nan=False)
        write_predictions(args.output_dir / "predictions.csv", days, forecasts, report["selected_xi"])
        if len(report["selected_xi"]) != len(MODEL_NAMES) or any(report["test_failures"].values()):
            raise SystemExit("Incomplete model backtest. See report.json and parameter-search.json for failures.")
    print(args.output_dir / "report.json")


if __name__ == "__main__":
    main()
