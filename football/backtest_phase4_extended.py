"""Add eight chronological out-of-sample EPL seasons using CC0 scores only."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import hashlib
from importlib.metadata import version
from itertools import product
from pathlib import Path
import subprocess
import sys

import backtest_penaltyblog as pb
from backtest_openfootball import fit_job, write_json
from backtest_rolling_origin import (PREDICTORS, common_matches, compare, complete_metrics,
                                     dataset_metrics, fixtures, forecasts_after_selection,
                                     search_elo, split_validation)
from phase4_data import SEASONS, load_extended

TEST_SEASONS = SEASONS[5:13]  # 2015/16 through 2022/23, disjoint from Phase 3 tests.
XI_CANDIDATES = (0.0, 0.00385, 0.0075)


def select_xi(pool, days):
    matches = fixtures(days)
    selection, candidates = {}, {name: [] for name in pb.MODEL_NAMES}
    rankings = {}
    for name, xi, probs, errors in pool.map(fit_job, product(pb.MODEL_NAMES, XI_CANDIDATES, (days,))):
        stats = complete_metrics(matches, probs)
        candidates[name].append(dict(xi=xi, metrics=stats, errors=errors))
        if not errors and len(probs) == len(matches):
            rank = (stats["log_loss"], xi)
            if name not in rankings or rank < rankings[name]:
                rankings[name], selection[name] = rank, xi
    return selection, candidates


def run_extended(leagues, data_audit, output, workers):
    matches = [match for season in SEASONS for match in leagues[1][season]]
    report = dict(window_days=pb.WINDOW, min_matches=pb.MIN_MATCHES, min_team_appearances=pb.MIN_APPEARANCES,
                  xi_grid=XI_CANDIDATES, test_seasons=TEST_SEASONS, seasons={})
    pooled = {name: {} for name in PREDICTORS}
    pooled_matches = []
    write_json(output / "historical-data-quality.json", data_audit)
    with (output / "extended-predictions.csv").open("x", newline="", encoding="utf-8") as out, \
            ProcessPoolExecutor(max_workers=workers) as pool:
        writer = csv.writer(out)
        writer.writerow(("season", "match_id", "prediction_date", "source_date", "source_time",
                         "history_matches", "actual", "predictor", "p_h", "p_d", "p_a"))
        for season in TEST_SEASONS:
            validation = SEASONS[SEASONS.index(season) - 1]
            selection_days, _ = split_validation(pb.schedule(matches, validation))
            test_days = pb.schedule(matches, season)
            selected, candidates = select_xi(pool, selection_days)
            elo_search, elo, _ = search_elo(selection_days)
            forecasts, failures = forecasts_after_selection(pool, test_days, selected, elo)
            evaluation = fixtures(test_days)
            common = common_matches(evaluation, forecasts)
            report["seasons"][season] = dict(validation=validation, selection_matches=len(fixtures(selection_days)),
                                            selected_xi=selected, xi_candidates=candidates,
                                            elo=elo, elo_candidates=elo_search, failures=failures,
                                            test_raw_matches=len(leagues[1][season]),
                                            metrics=dataset_metrics(evaluation, forecasts),
                                            paired=compare(common, forecasts),
                                            excluded=[row for day in test_days for row in day.excluded])
            pooled_matches.extend(evaluation)
            for name, probabilities in forecasts.items():
                pooled[name].update(probabilities)
            for day in test_days:
                for match in day.fixtures:
                    for name, probabilities in forecasts.items():
                        if match.match_id in probabilities:
                            writer.writerow((season, match.match_id, match.day, match.source_date, match.source_time,
                                             len(day.history), match.result, name, *probabilities[match.match_id]))
            print(f"{season}: {len(common)}/{len(evaluation)} common eligible, xi={selected}", flush=True)
    report["pooled"] = dataset_metrics(pooled_matches, pooled)
    report["pooled_paired"] = compare(common_matches(pooled_matches, pooled), pooled)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json-repository", type=Path, required=True)
    parser.add_argument("--companion-repository", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.output.resolve().is_relative_to(root) or args.workers < 1:
        parser.error("Use a new output directory outside the repository and a positive worker count")
    if sys.version_info[:3] != (3, 12, 14) or version("penaltyblog") != "1.13.2":
        parser.error("Expected Python 3.12.14 and Penaltyblog 1.13.2")
    leagues, audit = load_extended(args.json_repository, args.companion_repository)
    args.output.mkdir(mode=0o700)
    report = run_extended(leagues, audit, args.output, args.workers)
    report.update(python=sys.version.split()[0], penaltyblog=version("penaltyblog"),
                  git_head=subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip(),
                  code_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in
                               (Path(__file__), Path(__file__).with_name("phase4_data.py"))})
    write_json(args.output / "extended-report.json", report)


if __name__ == "__main__":
    main()
