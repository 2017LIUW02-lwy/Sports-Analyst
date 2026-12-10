"""Three chronological OpenFootball folds with temperature scaling and paired inference."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
import hashlib
from importlib.metadata import version
from itertools import accumulate, combinations, product
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
from scipy.optimize import minimize_scalar

import backtest_penaltyblog as pb
from backtest_openfootball import (
    ELO_GRID, INITIAL_ELO, complete_metrics, elo_predictions, fit_job, load_matches, write_json,
)
from import_openfootball import COMMIT

FOLDS = (("2022-23", "2023-24"), ("2023-24", "2024-25"), ("2024-25", "2025-26"))
XI = (0.0, 0.0005, 0.00095, 0.0019, 0.00285, 0.00385, 0.005, 0.0075, 0.01)
PREDICTORS = (*pb.MODEL_NAMES, "elo", "rolling_frequency")
TEMPERATURE_BOUNDS = (0.25, 4.0)
BOOTSTRAP_DRAWS = 10000
BOOTSTRAP_SEED = 64271


def split_validation(days):
    """Choose the whole-date boundary nearest 60% of the eligible matches."""
    counts = list(accumulate(len(day.fixtures) for day in days))
    total = counts[-1] if counts else 0
    boundaries = [i for i, count in enumerate(counts[:-1], 1) if 0 < count < total]
    if not boundaries:
        raise ValueError("Validation requires eligible fixtures on multiple dates")
    cut = min(boundaries, key=lambda i: (abs(5 * counts[i - 1] - 3 * total), i))
    return days[:cut], days[cut:]


def fixtures(days):
    return [m for day in days for m in day.fixtures]


def temperature_scale(probabilities, temperature):
    if not math.isfinite(temperature) or temperature <= 0:
        raise ValueError("Temperature must be finite and positive")
    if temperature == 1.0:
        return pb.validated_probabilities(probabilities)
    logits = [math.log(max(p, 1e-15)) / temperature for p in probabilities]
    peak = max(logits)
    weights = [math.exp(v - peak) for v in logits]
    return pb.validated_probabilities(w / sum(weights) for w in weights)


def fit_temperature(matches, forecasts):
    pairs = [(pb.OUTCOMES.index(m.result), forecasts[m.match_id]) for m in matches if m.match_id in forecasts]
    if not pairs:
        return dict(temperature=None, matches=0, bounds=TEMPERATURE_BOUNDS, success=False,
                    reason="No calibration predictions")

    def loss(temperature):
        return -sum(math.log(max(temperature_scale(p, temperature)[k], 1e-15)) for k, p in pairs) / len(pairs)

    result = minimize_scalar(loss, bounds=TEMPERATURE_BOUNDS, method="bounded", options={"xatol": 1e-8})
    if not result.success or not math.isfinite(result.fun):
        return dict(temperature=None, matches=len(pairs), bounds=TEMPERATURE_BOUNDS, success=False,
                    reason=str(result.message))
    candidates = (*TEMPERATURE_BOUNDS, 1.0, float(result.x))
    temperature = min(candidates, key=lambda t: (loss(t), abs(t - 1.0)))
    return dict(temperature=temperature, matches=len(pairs), bounds=TEMPERATURE_BOUNDS, success=True,
                calibration_log_loss_raw=loss(1.0), calibration_log_loss_scaled=loss(temperature),
                at_boundary=temperature in TEMPERATURE_BOUNDS)


def holm(p_values):
    ordered = sorted(p_values, key=p_values.__getitem__)
    adjusted, previous = {}, 0.0
    for i, key in enumerate(ordered):
        previous = min(1.0, max(previous, (len(ordered) - i) * p_values[key]))
        adjusted[key] = previous
    return adjusted


def losses(probabilities, result):
    return (-math.log(max(probabilities[result], 1e-15)),
            sum((p - (i == result)) ** 2 for i, p in enumerate(probabilities)))


def paired_bootstrap(matches, first, second, draws=BOOTSTRAP_DRAWS):
    blocks = defaultdict(list)
    for match in matches:
        if match.match_id in first and match.match_id in second:
            k = pb.OUTCOMES.index(match.result)
            delta = np.subtract(losses(first[match.match_id], k), losses(second[match.match_id], k))
            blocks[(match.season, *match.day.isocalendar()[:2])].append(delta)
    if not blocks:
        return {"matches": 0, "blocks": 0, "draws": draws}
    strata = defaultdict(list)
    for (season, _, _), values in sorted(blocks.items()):
        strata[season].append((*np.sum(values, axis=0), len(values)))
    observed = np.sum([block for stratum in strata.values() for block in stratum], axis=0)
    means = observed[:2] / observed[2]
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    sampled = np.zeros((draws, 3))
    for stratum in strata.values():
        values = np.array(stratum)
        indices = rng.integers(len(values), size=(draws, len(values)))
        sampled += values[indices].sum(axis=1)
    estimates = sampled[:, :2] / sampled[:, 2:3]
    output = dict(matches=int(observed[2]), blocks=len(blocks), draws=draws)
    for metric, index in (("log_loss", 0), ("brier", 1)):
        estimate = means[index]
        values = estimates[:, index]
        ci = np.quantile(values, [0.025, 0.975]).tolist()
        # Recenter the paired bootstrap distribution under the null difference of zero.
        p = (1 + np.count_nonzero(np.abs(values - estimate) >= abs(estimate) - 1e-15)) / (1 + draws)
        output[metric] = dict(difference=float(estimate), ci95=ci, p_value=float(p))
    return output


def common_matches(matches, forecasts):
    common_ids = set.intersection(*(set(item) for item in forecasts.values()))
    return [m for m in matches if m.match_id in common_ids]


def compare(matches, forecasts):
    model_pairs = list(combinations(pb.MODEL_NAMES, 2))
    pairs = model_pairs + [(name, "elo") for name in pb.MODEL_NAMES]
    paired = {}
    for first, second in pairs:
        paired[f"{first} vs {second}"] = dict(first=first, second=second, **paired_bootstrap(
            matches, forecasts[first], forecasts[second]))
    for metric in ("log_loss", "brier"):
        adjusted = holm({name: p[metric]["p_value"] for name, p in paired.items() if metric in p})
        for name, value in adjusted.items():
            paired[name][metric]["holm_p"] = value
    return paired


def dataset_metrics(matches, forecasts):
    common = common_matches(matches, forecasts)
    return dict(eligible=len(matches), common_matches=len(common),
                same_match_ids=all(len(p) == len(common) for p in forecasts.values()),
                individual={name: complete_metrics(matches, p) for name, p in forecasts.items()},
                common={name: complete_metrics(common, p) for name, p in forecasts.items()},
                coverage={name: len(p) / len(matches) if matches else None for name, p in forecasts.items()},
                missing_predictions={name: len(matches) - len(p) for name, p in forecasts.items()})


def search_xi(pool, days):
    matches = fixtures(days)
    search, selected, predictions = defaultdict(list), {}, {}
    jobs = [(name, xi, days) for name, xi in product(pb.MODEL_NAMES, XI)]
    best = {}
    for name, xi, forecast, errors in pool.map(fit_job, jobs):
        metrics = complete_metrics(matches, forecast)
        complete = len(forecast) == len(matches) and not errors
        entry = dict(xi=xi, complete=complete, metrics=metrics, failures=errors)
        search[name].append(entry)
        if complete:
            rank = (metrics["log_loss"], xi)
            if name not in best or rank < best[name]:
                best[name], selected[name], predictions[name] = rank, xi, forecast
        print(f"Selection: {name} xi={xi:.5f} {len(forecast)}/{len(matches)} predicted", flush=True)
    return dict(search), selected, predictions


def search_elo(days):
    matches = fixtures(days)
    candidates, best = [], None
    for config in ELO_GRID:
        predictions = elo_predictions(days, config)
        loss = pb.score(matches, predictions)["log_loss"]
        candidates.append(dict(k=config[0], home_advantage=config[1], draw_weight=config[2], log_loss=loss))
        rank = (loss, config)
        if best is None or rank < best:
            best, best_predictions = rank, predictions
    return candidates, best[1], best_predictions


def forecasts_after_selection(pool, days, selected, elo):
    forecasts = dict.fromkeys(pb.MODEL_NAMES)
    errors = {}
    jobs = [(name, xi, days) for name, xi in selected.items()]
    for name, _, forecast, failures in pool.map(fit_job, jobs):
        forecasts[name], errors[name] = forecast, failures
    for name in pb.MODEL_NAMES:
        if forecasts[name] is None:
            forecasts[name] = {}
            errors[name] = [dict(operation="parameter_selection", affected_matches=len(fixtures(days)),
                                 reason="No xi achieved full selection coverage")]
    forecasts["elo"] = elo_predictions(days, elo)
    forecasts["rolling_frequency"] = pb.baselines(days)["rolling_frequency"]
    return forecasts, errors


def apply_temperatures(forecasts, temperatures):
    return {
        name: ({match_id: temperature_scale(p, temperatures[name]["temperature"]) for match_id, p in rows.items()}
               if temperatures[name]["success"] else {})
        for name, rows in forecasts.items()
    }


def write_rows(writer, fold, phase, days, raw, scaled):
    for day in days:
        for match in day.fixtures:
            for name in PREDICTORS:
                if match.match_id not in raw.get(name, {}):
                    continue
                writer.writerow((fold, phase, match.season, match.match_id, match.source_date, match.source_time,
                                 day.day.isoformat(), len(day.history), match.result, name,
                                 *raw[name][match.match_id], *scaled.get(name, {}).get(match.match_id, ("",) * 3)))


def run_fold(index, matches, validation, test, pool, output, writer):
    selection_days, calibration_days = split_validation(pb.schedule(matches, validation))
    test_days = pb.schedule(matches, test)
    samples = {phase: fixtures(days) for phase, days in
               (("selection", selection_days), ("calibration", calibration_days), ("test", test_days))}
    if not samples["test"]:
        raise ValueError(f"No eligible test matches in {test}")
    print(f"Fold {index}: selection/calibration/test = " + "/".join(str(len(x)) for x in samples.values()),
          flush=True)
    search, selected, selection = search_xi(pool, selection_days)
    elo_search, elo, selection["elo"] = search_elo(selection_days)
    selection["rolling_frequency"] = pb.baselines(selection_days)["rolling_frequency"]
    write_json(output / f"fold-{index}-search.json", dict(xi=search, elo=elo_search))

    calibration, calibration_errors = forecasts_after_selection(pool, calibration_days, selected, elo)
    temperatures = {name: fit_temperature(samples["calibration"], calibration[name]) for name in PREDICTORS}
    parameters = dict(xi=selected, upper_grid_boundary=[name for name, xi in selected.items() if xi == max(XI)],
                      elo=dict(initial_rating=INITIAL_ELO, k=elo[0], home_advantage=elo[1], draw_weight=elo[2]),
                      temperatures=temperatures)
    write_json(output / f"fold-{index}-parameters.json", parameters)
    test_raw, test_errors = forecasts_after_selection(pool, test_days, selected, elo)
    test_scaled = apply_temperatures(test_raw, temperatures)
    calibration_scaled = apply_temperatures(calibration, temperatures)
    write_rows(writer, index, "selection", selection_days, selection, {})
    write_rows(writer, index, "calibration", calibration_days, calibration, calibration_scaled)
    write_rows(writer, index, "test", test_days, test_raw, test_scaled)
    raw_validation = sum(len(day.fixtures) + len(day.excluded) for day in selection_days + calibration_days)
    raw_test = sum(len(day.fixtures) + len(day.excluded) for day in test_days)
    audit = dict(id=index, validation_season=validation, test_season=test, raw_validation=raw_validation,
                 raw_test=raw_test, parameters=parameters,
                 samples={phase: len(rows) for phase, rows in samples.items()},
                 daily_training={phase: [pb.day_audit(day) for day in days] for phase, days in
                                 (("selection", selection_days), ("calibration", calibration_days), ("test", test_days))},
                 failures=dict(calibration=calibration_errors, test=test_errors,
                               calibration_parameters={name: t["reason"] for name, t in temperatures.items()
                                                       if not t["success"]}),
                 selection=dataset_metrics(samples["selection"], {name: selection.get(name, {}) for name in PREDICTORS}),
                 calibration={mode: dataset_metrics(samples["calibration"], forecasts) for mode, forecasts in
                              (("raw", calibration), ("scaled", calibration_scaled))},
                 test={mode: dataset_metrics(samples["test"], forecasts) for mode, forecasts in
                       (("raw", test_raw), ("scaled", test_scaled))})
    print(f"Fold {index} completed: {parameters['xi']}", flush=True)
    return audit, samples["test"], test_raw, test_scaled


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.output_dir.resolve().is_relative_to(root) or args.workers < 1:
        parser.error("Use a new output directory outside the repository and a positive worker count")
    if sys.version_info[:3] != (3, 12, 14) or version("penaltyblog") != "1.13.2":
        parser.error("Expected Python 3.12.14 and Penaltyblog 1.13.2")
    sha = hashlib.sha256(args.database.read_bytes()).hexdigest()
    if sha != args.expected_sha256:
        parser.error("Database SHA-256 mismatch")
    matches, sources = load_matches(args.database)
    args.output_dir.mkdir(mode=0o700)
    report = dict(database_sha256=sha, source_commit=COMMIT, sources=sources, window=pb.WINDOW,
                  minimum_training_matches=pb.MIN_MATCHES, minimum_team_appearances=pb.MIN_APPEARANCES,
                  xi_candidates=XI, bootstrap_draws=BOOTSTRAP_DRAWS, bootstrap_seed=BOOTSTRAP_SEED,
                  libraries={lib: version(lib) for lib in ("penaltyblog", "numpy", "scipy")},
                  python=sys.version.split()[0], folds=[])
    pooled = {mode: {name: {} for name in PREDICTORS} for mode in ("raw", "scaled")}
    pooled_matches, statistics = [], {}
    with (args.output_dir / "predictions.csv").open("x", newline="", encoding="utf-8") as csv_file, \
            ProcessPoolExecutor(max_workers=args.workers) as pool:
        writer = csv.writer(csv_file)
        writer.writerow(("fold", "phase", "season", "match_id", "source_date", "source_time",
                         "cutoff_exclusive", "history_matches", "actual", "predictor",
                         "raw_h", "raw_d", "raw_a", "scaled_h", "scaled_d", "scaled_a"))
        for index, (validation, test) in enumerate(FOLDS, 1):
            fold, test_matches, raw, scaled = run_fold(index, matches, validation, test, pool, args.output_dir, writer)
            report["folds"].append(fold)
            pooled_matches.extend(test_matches)
            statistics[test] = {}
            for mode, forecasts in (("raw", raw), ("scaled", scaled)):
                statistics[test][mode] = compare(common_matches(test_matches, forecasts), forecasts)
                for name, p in forecasts.items():
                    pooled[mode][name].update(p)
    assert len({m.match_id for m in pooled_matches}) == len(pooled_matches)
    report["pooled"] = {mode: dataset_metrics(pooled_matches, forecasts) for mode, forecasts in pooled.items()}
    statistics["pooled"] = {mode: compare(common_matches(pooled_matches, forecasts), forecasts)
                            for mode, forecasts in pooled.items()}
    report["git_head"] = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    report["code_sha256"] = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in
                            (Path(__file__), Path(pb.__file__), Path(__file__).with_name("backtest_openfootball.py"),
                             Path(__file__).with_name("import_openfootball.py"))}
    write_json(args.output_dir / "report.json", report)
    write_json(args.output_dir / "paired-bootstrap.json", statistics)
    if any(report["pooled"][mode]["missing_predictions"][name] for mode in pooled for name in PREDICTORS):
        raise SystemExit("Incomplete coverage; see failure diagnostics in the reports.")


if __name__ == "__main__":
    main()
