"""Run a strictly chronological Penaltyblog and Elo evaluation on OpenFootball."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from datetime import date
import hashlib
from importlib.metadata import version
from itertools import groupby, product
import json
import math
from pathlib import Path
import random
import sqlite3
from statistics import mean
import subprocess
import sys

import backtest_penaltyblog as pb
from import_openfootball import COMMIT, HASHES, LICENSE

INITIAL_ELO = 1500
ELO_GRID = tuple(product((10, 20, 40), (0, 50, 100), (0.6, 0.9)))


def load_matches(database):
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        sources = db.execute("SELECT season, git_commit, sha256, license, quality_json FROM sources").fetchall()
        if {s: (c, h, l) for s, c, h, l, _ in sources} != {
                season: (COMMIT, sha, LICENSE) for season, sha in HASHES.items()}:
            raise ValueError("Database provenance differs from pinned OpenFootball sources")
        quality = {season: json.loads(q) for season, _, _, _, q in sources}
        if any(q["teams"] != 20 or not q["complete_round_robin"] or q["duplicate_fixtures"]
               or q["invalid_full_time"] for q in quality.values()):
            raise ValueError("OpenFootball quality checks failed")
        rows = db.execute("""
            SELECT match_id, season, match_date, source_date, COALESCE(source_time, ''),
                   home_team_id, away_team_id, home_goals, away_goals, result
            FROM scored_matches ORDER BY match_date, match_id
        """)
        matches = [pb.Match(match_id, season, date.fromisoformat(day), *rest)
                   for match_id, season, day, *rest in rows]
    if Counter(m.season for m in matches) != Counter({s: q["scored_fixtures"] for s, q in quality.items()}):
        raise ValueError("Scored match counts disagree with source audit")
    return matches, quality


def elo_distribution(home_rating, away_rating, home_advantage, draw_weight):
    strength = 10 ** ((home_rating + home_advantage - away_rating) / 800)
    draw = draw_weight * strength
    home = strength ** 2
    total = home + draw + 1
    return home / total, draw / total, 1 / total


def elo_ratings(history, k, home_advantage, draw_weight):
    ratings = defaultdict(lambda: INITIAL_ELO)
    for _, batch in groupby(history, key=lambda match: match.day):
        changes = defaultdict(float)
        for match in batch:
            p_home, p_draw, _ = elo_distribution(ratings[match.home], ratings[match.away],
                                                home_advantage, draw_weight)
            actual = {"H": 1, "D": 0.5, "A": 0}[match.result]
            change = k * (actual - p_home - 0.5 * p_draw)
            changes[match.home] += change
            changes[match.away] -= change
        for team, change in changes.items():
            ratings[team] += change
    return ratings


def elo_predictions(days, parameters):
    k, home_advantage, draw_weight = parameters
    result = {}
    for day in days:
        if not day.fixtures:
            continue
        ratings = elo_ratings(day.history, k, home_advantage, draw_weight)
        for match in day.fixtures:
            result[match.match_id] = pb.validated_probabilities(
                elo_distribution(ratings[match.home], ratings[match.away], home_advantage, draw_weight)
            )
    return result


def fit_job(job):
    from penaltyblog import models

    name, xi, days = job
    predictions, failures = pb.fit_and_predict(days, getattr(models, name), models.dixon_coles_weights, xi)
    return name, xi, predictions, failures


def run_jobs(pool, jobs, phase):
    for name, xi, predictions, failures in pool.map(fit_job, jobs):
        print(f"{phase}: {name} xi={xi:.5f}, predicted={len(predictions)}, failed groups={len(failures)}",
              flush=True)
        yield name, xi, predictions, failures


def complete_metrics(fixtures, predictions):
    metrics = pb.score(fixtures, predictions)
    for calibration in metrics.get("calibration", {}).values():
        nonempty = {entry["bin"]: entry for entry in calibration["bins"]}
        calibration["bins"] = [nonempty.get(i, dict(bin=i, count=0, mean_probability=None,
                                                   observed_frequency=None)) for i in range(10)]
    return metrics


def paired_log_loss(fixtures, first, second):
    """Calendar-week block bootstrap for paired loss differences."""
    by_week = defaultdict(list)
    for match in fixtures:
        if match.match_id in first and match.match_id in second:
            k = pb.OUTCOMES.index(match.result)
            a, b = first[match.match_id][k], second[match.match_id][k]
            by_week[match.day.isocalendar()[:2]].append(math.log(max(b, 1e-15)) - math.log(max(a, 1e-15)))
    blocks = [(sum(values), len(values)) for values in by_week.values()]
    total = sum(count for _, count in blocks)
    if not total:
        return dict(matches=0)
    difference = sum(loss for loss, _ in blocks) / total
    rng = random.Random(3401)
    samples = []
    for _ in range(2000):
        draw = rng.choices(blocks, k=len(blocks))
        samples.append(sum(loss for loss, _ in draw) / sum(count for _, count in draw))
    samples.sort()
    interval = [samples[50], samples[1949]] if len(blocks) > 1 else None
    return dict(matches=total, weekly_blocks=len(blocks), difference=difference, interval_95=interval)


def compare_split(fixtures, forecasts, failures):
    common_ids = set.intersection(*(set(p) for p in forecasts.values()))
    common = [match for match in fixtures if match.match_id in common_ids]
    return dict(common_matches=len(common), same_match_ids=all(set(p) == common_ids for p in forecasts.values()),
                individual={name: complete_metrics(fixtures, p) for name, p in forecasts.items()},
                common={name: complete_metrics(common, p) for name, p in forecasts.items()},
                missing_predictions={name: len(fixtures) - len(p) for name, p in forecasts.items()},
                failures=failures,
                paired_log_loss={name: {baseline: paired_log_loss(common, p, forecasts[baseline])
                                        for baseline in ("elo", "rolling_frequency")}
                                 for name, p in forecasts.items() if name in pb.MODEL_NAMES})


def run_backtest(matches, quality, output, workers):
    days = {split: pb.schedule(matches, season) for split, season in pb.SPLITS.items()}
    fixtures = {split: [m for day in schedule for m in day.fixtures] for split, schedule in days.items()}
    if not all(fixtures.values()):
        raise ValueError("Validation and test must both have eligible fixtures")
    forecasts = {split: {"rolling_frequency": pb.baselines(schedule)["rolling_frequency"]}
                 for split, schedule in days.items()}
    parameters, best, elo_search = {}, {}, []
    for config in ELO_GRID:
        predictions = elo_predictions(days["validation"], config)
        metrics = pb.score(fixtures["validation"], predictions)
        elo_search.append(dict(k=config[0], home_advantage=config[1], draw_weight=config[2],
                               log_loss=metrics["log_loss"]))
        rank = (metrics["log_loss"], config)
        if "elo" not in best or rank < best["elo"]:
            best["elo"], parameters["elo"] = rank, config
            forecasts["validation"]["elo"] = predictions
    forecasts["test"]["elo"] = elo_predictions(days["test"], parameters["elo"])

    validation_jobs = [(name, xi, days["validation"]) for name, xi in product(pb.MODEL_NAMES, pb.XI_GRID)]
    search = {name: [] for name in pb.MODEL_NAMES}
    failures = {"validation": {}, "test": {}}
    sensitivity = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for name, xi, predictions, errors in run_jobs(pool, validation_jobs, "validation"):
            metrics = complete_metrics(fixtures["validation"], predictions)
            complete = not errors and len(predictions) == len(fixtures["validation"])
            search[name].append(dict(xi=xi, metrics=metrics, failures=errors, complete=complete))
            if complete and (name not in best or (metrics["log_loss"], xi) < best[name]):
                best[name] = (metrics["log_loss"], xi)
                parameters[name] = xi
                forecasts["validation"][name] = predictions
                failures["validation"][name] = errors
        selected = {name: parameters[name] for name in pb.MODEL_NAMES if name in parameters}
        write_json(output / "parameter-search.json", dict(penaltyblog=search, elo=elo_search))
        write_json(output / "selected-parameters.json", dict(xi=selected, elo=dict(
            initial_rating=INITIAL_ELO, k=parameters["elo"][0], home_advantage=parameters["elo"][1],
            draw_weight=parameters["elo"][2])))
        jobs = [(name, xi, days["test"]) for name, chosen in selected.items() for xi in sorted({0.0, chosen})]
        for name, xi, predictions, errors in run_jobs(pool, jobs, "test"):
            if xi == selected[name]:
                forecasts["test"][name] = predictions
                failures["test"][name] = errors
            sensitivity.setdefault(name, {})[str(xi)] = (predictions, errors)

    diagnostic = {}
    for name, variants in sensitivity.items():
        common_ids = set.intersection(*(set(p) for p, _ in variants.values()))
        common = [m for m in fixtures["test"] if m.match_id in common_ids]
        chosen, reference = variants[str(selected[name])][0], variants["0.0"][0]
        diagnostic[name] = dict(common_matches=len(common),
                                selected_minus_zero=paired_log_loss(common, chosen, reference),
                                candidates={xi: dict(metrics=complete_metrics(common, p), failures=e)
                                            for xi, (p, e) in variants.items()})
    report = dict(source_commit=COMMIT, window_days=pb.WINDOW, min_training_matches=pb.MIN_MATCHES,
                  min_team_appearances=pb.MIN_APPEARANCES, source_quality=quality,
                  selected_xi=selected, elo_parameters=dict(initial_rating=INITIAL_ELO, k=parameters["elo"][0],
                  home_advantage=parameters["elo"][1], draw_weight=parameters["elo"][2]),
                  test_sensitivity_vs_fixed_zero=diagnostic, splits={})

    for split in days:
        for name in pb.MODEL_NAMES:
            forecasts[split].setdefault(name, {})
        split_report = compare_split(fixtures[split], forecasts[split], failures[split])
        split_report.update(season=pb.SPLITS[split], source_records=quality[pb.SPLITS[split]]["raw_records"],
                            eligible=len(fixtures[split]), daily_training=[pb.day_audit(day) for day in days[split]],
                            exclusions=dict(Counter(reason for day in days[split] for match in day.excluded
                                                    for reason in match["reasons"])))
        report["splits"][split] = split_report
    pb.write_predictions(output / "predictions.csv", days, forecasts, selected)
    return report


def write_json(path, payload):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, allow_nan=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.output_dir.resolve().is_relative_to(root) or args.workers < 1:
        parser.error("Use a new output directory outside the repository and at least one worker")
    if sys.version_info[:3] != (3, 12, 14) or version("penaltyblog") != "1.13.2":
        parser.error("Expected Python 3.12.14 and Penaltyblog 1.13.2")
    digest = hashlib.sha256(args.database.read_bytes()).hexdigest()
    if digest != args.expected_sha256:
        parser.error("Database SHA-256 mismatch")
    matches, quality = load_matches(args.database)
    args.output_dir.mkdir(mode=0o700)
    report = run_backtest(matches, quality, args.output_dir, args.workers)
    report.update(database_sha256=digest, python=sys.version.split()[0], sqlite=sqlite3.sqlite_version,
                  libraries={name: version(name) for name in ("penaltyblog", "numpy", "scipy")},
                  git_head=subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip(),
                  code_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in
                               (Path(__file__), Path(pb.__file__), Path(__file__).with_name("import_openfootball.py"))})
    write_json(args.output_dir / "report.json", report)
    if len(report["selected_xi"]) != len(pb.MODEL_NAMES) or any(
            report["splits"]["test"]["missing_predictions"].values()):
        raise SystemExit("Some eligible matches lack predictions. See report and parameter-search diagnostics.")


if __name__ == "__main__":
    main()
