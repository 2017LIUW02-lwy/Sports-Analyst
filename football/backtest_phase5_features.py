"""Evaluate one pre-match feature group as a regularized correction to fixed probabilities."""

import argparse
from collections import defaultdict
import csv
from dataclasses import dataclass
from datetime import timedelta
import hashlib
from importlib.metadata import version
from pathlib import Path
import subprocess
import sys

import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp

from backtest_openfootball import complete_metrics, write_json
import backtest_penaltyblog as pb
from backtest_rolling_origin import holm, paired_bootstrap
from phase4_data import load_extended
from prematch_features import FORM_NAMES, SCHEDULE_NAMES, build_features

BASELINES = ("elo", "PoissonGoalsModel")
CONTEXT = "BivariatePoissonGoalModel"
TEST_SEASONS = ("2018-19", "2019-20", "2020-21", "2021-22", "2022-23")
RIDGES = (0.001, 0.01, 0.1, 1.0)


@dataclass(frozen=True)
class Correction:
    center: np.ndarray
    scale: np.ndarray
    coefficients: np.ndarray


def predict(correction, covariates, base_probabilities):
    features = (np.asarray(covariates) - correction.center) / correction.scale
    delta = features @ correction.coefficients
    logits = np.log(np.maximum(base_probabilities, 1e-15))
    logits[:, :2] += delta
    return np.exp(logits - logsumexp(logits, axis=1, keepdims=True))


def fit(covariates, base_probabilities, outcomes, ridge):
    x = np.asarray(covariates)
    center = x.mean(axis=0)
    scale = np.where(x.std(axis=0) > 1e-12, x.std(axis=0), 1.0)
    normalized = (x - center) / scale
    targets = np.eye(3)[outcomes]
    offsets = np.log(np.maximum(base_probabilities, 1e-15))
    count, dimensions = normalized.shape

    def objective(parameters):
        matrix = parameters.reshape(dimensions, 2)
        logits = offsets.copy()
        logits[:, :2] += normalized @ matrix
        log_probs = logits - logsumexp(logits, axis=1, keepdims=True)
        loss = -(targets * log_probs).sum() / count + ridge * np.square(matrix).sum() / 2
        gradient = normalized.T @ (np.exp(log_probs) - targets)[:, :2] / count + ridge * matrix
        return loss, gradient.ravel()

    result = minimize(objective, np.zeros(dimensions * 2), jac=True, method="L-BFGS-B",
                      options={"maxiter": 400, "gtol": 1e-8, "ftol": 1e-11})
    if not result.success or not np.isfinite(result.x).all():
        raise ValueError(f"Feature correction optimizer: {result.message}")
    return Correction(center, scale, result.x.reshape(dimensions, 2))


def load_archived(path, match_lookup):
    by_season = defaultdict(lambda: defaultdict(dict))
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            name = row["predictor"]
            if name not in (*BASELINES, CONTEXT):
                continue
            match = match_lookup[row["match_id"]]
            if (row["season"], row["actual"], row["prediction_date"]) != (match.season, match.result, str(match.day)):
                raise ValueError(f"Archive identity mismatch: {match.match_id}")
            data = by_season[match.season][name]
            if match.match_id in data:
                raise ValueError("Duplicate archived baseline prediction")
            data[match.match_id] = pb.validated_probabilities(row[f"p_{outcome}"] for outcome in "hda")
    for season, players in by_season.items():
        if set(players) != {*BASELINES, CONTEXT} or any(set(rows) != set(players["elo"]) for rows in players.values()):
            raise ValueError(f"Archived predictors lack exact common IDs: {season}")
    return dict(by_season)


def prior_training(matches, cutoff):
    lower = cutoff - timedelta(days=pb.WINDOW)
    return [m for m in matches if lower <= m.day < cutoff]


def arrays(matches, features, probs):
    return ([features[m.match_id] for m in matches], [probs[m.match_id] for m in matches],
            np.asarray([pb.OUTCOMES.index(m.result) for m in matches], dtype=int))


def realize(correction, matches, features, probs):
    x = [features[m.match_id] for m in matches]
    base = [probs[m.match_id] for m in matches]
    values = predict(correction, x, base)
    return {m.match_id: pb.validated_probabilities(p) for m, p in zip(matches, values, strict=True)}


def select_and_predict(train, validation, refit, test, features, probs):
    if not (max(m.day for m in train) < min(m.day for m in validation)
            and max(m.day for m in refit) < min(m.day for m in test)):
        raise ValueError("Training stages overlap a validation or test date")
    results = []
    x, p, y = arrays(train, features, probs)
    for ridge in RIDGES:
        try:
            candidate = fit(x, p, y, ridge)
            forecast = realize(candidate, validation, features, probs)
            results.append(dict(ridge=ridge, log_loss=pb.score(validation, forecast)["log_loss"]))
        except ValueError as error:
            results.append(dict(ridge=ridge, failure=str(error)))
    available = [row for row in results if "log_loss" in row]
    if not available:
        raise ValueError(f"All validation candidates failed: {results}")
    chosen = min(available, key=lambda x: (x["log_loss"], -x["ridge"]))["ridge"]
    correction = fit(*arrays(refit, features, probs), chosen)
    forecast = realize(correction, test, features, probs)
    return forecast, dict(selected_ridge=chosen, validation_trials=results,
                          scaling_center=correction.center.tolist(), scaling_sd=correction.scale.tolist(),
                          coefficient_hda_reference_away=correction.coefficients.tolist())


def group_experiment(group, matches, archive, output):
    lookup = {m.match_id: m for m in matches}
    all_by_model = {name: {mid: p for by_model in archive.values() for mid, p in by_model[name].items()}
                    for name in (*BASELINES, CONTEXT)}
    archive_matches = sorted((lookup[mid] for mid in all_by_model["elo"]), key=lambda m: (m.day, m.match_id))
    by_season = {season: [m for m in archive_matches if m.season == season] for season in archive}
    features, cutoffs = build_features(matches, set(all_by_model["elo"]), group)
    report = dict(group=group, feature_names=FORM_NAMES if group == "A" else SCHEDULE_NAMES,
                  expected_test_seasons=TEST_SEASONS, folds={}, failures=[])
    pooled_matches = []
    pooled = {name: {} for name in BASELINES}
    with (output / f"predictions-{group}.csv").open("x", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("group", "season", "match_id", "prediction_date", "feature_last_date", "result", "base",
                         "base_h", "base_d", "base_a", "aug_h", "aug_d", "aug_a"))
        for season in TEST_SEASONS:
            year = int(season[:4])
            validation_season = f"{year - 1}-{year % 100:02}"
            test, validation = by_season[season], by_season[validation_season]
            train = prior_training(archive_matches, validation[0].day)
            refit = prior_training(archive_matches, test[0].day)
            pooled_matches.extend(test)
            info = dict(selection_train=len(train), validation=len(validation), refit=len(refit), test=len(test),
                        validation_start=str(validation[0].day), test_start=str(test[0].day),
                        selection_last_training_date=str(train[-1].day), refit_last_training_date=str(refit[-1].day),
                        bivariate_context=complete_metrics(test, all_by_model[CONTEXT]), comparisons={})
            for name in BASELINES:
                base = all_by_model[name]
                try:
                    augmented, settings = select_and_predict(train, validation, refit, test, features, base)
                except ValueError as error:
                    report["failures"].append(dict(season=season, baseline=name, error=str(error)))
                    continue
                pooled[name].update(augmented)
                info["comparisons"][name] = dict(settings=settings, base=complete_metrics(test, base),
                                                augmented=complete_metrics(test, augmented),
                                                paired=paired_bootstrap(test, augmented, base))
                for match in test:
                    key = match.match_id
                    writer.writerow((group, season, key, match.day, cutoffs[key], match.result, name,
                                     *base[key], *augmented[key]))
            report["folds"][season] = info
            print(f"{group} {season}: {len(test)} matches, {len(info['comparisons'])} model comparisons", flush=True)
    report["pooled"] = {}
    for name in BASELINES:
        shared = [m for m in pooled_matches if m.match_id in pooled[name]]
        report["pooled"][name] = dict(base=complete_metrics(shared, all_by_model[name]),
                                     augmented=complete_metrics(shared, pooled[name]),
                                     paired=paired_bootstrap(shared, pooled[name], all_by_model[name]))
    report["pooled_bivariate_context"] = complete_metrics(pooled_matches, all_by_model[CONTEXT])
    return report


def multiplicity(reports):
    result = {}
    scopes = (*TEST_SEASONS, "pooled")
    for scope in scopes:
        for metric in ("log_loss", "brier"):
            raw = {}
            for report in reports:
                pairs = report["pooled"] if scope == "pooled" else report["folds"][scope]["comparisons"]
                for name, values in pairs.items():
                    if metric in values["paired"]:
                        raw[f"{report['group']} + {name}"] = values["paired"][metric]["p_value"]
            result.setdefault(scope, {})[metric] = dict(raw=raw, holm=holm(raw), planned_family_size=4)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=("A", "C", "multiplicity"), required=True)
    for name in ("json-repository", "companion-repository", "baseline-predictions", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.output.resolve().is_relative_to(root):
        parser.error("Keep experimental inputs and outputs outside the repository")
    args.output.mkdir(exist_ok=True, mode=0o700)
    if args.group == "multiplicity":
        import json

        reports = [json.loads((args.output / f"report-{group}.json").read_text()) for group in ("A", "C")]
        if reports[0]["baseline_predictions_sha256"] != reports[1]["baseline_predictions_sha256"] or any(
                report["failures"] for report in reports):
            parser.error("Multiplicity requires a common baseline archive and complete experiments")
        write_json(args.output / "feature-holm.json", multiplicity(reports))
        return
    leagues, provenance = load_extended(args.json_repository, args.companion_repository)
    matches = [m for rows in leagues[1].values() for m in rows]
    archive = load_archived(args.baseline_predictions, {m.match_id: m for m in matches})
    report = group_experiment(args.group, matches, archive, args.output)
    report.update(source_commit=provenance["json_commit"], source_license=provenance["license"],
                  baseline_predictions_sha256=hashlib.sha256(args.baseline_predictions.read_bytes()).hexdigest(),
                  source_day_rule="strictly earlier league fixture dates; no timezone conversion",
                  python=sys.version.split()[0], libraries={name: version(name) for name in ("numpy", "scipy", "penaltyblog")},
                  git_head=subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip(),
                  code_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in
                               (Path(__file__), Path(__file__).with_name("prematch_features.py"))})
    write_json(args.output / f"report-{args.group}.json", report)
    if report["failures"]:
        raise SystemExit("Incomplete feature experiment; see the recorded failures.")


if __name__ == "__main__":
    main()
