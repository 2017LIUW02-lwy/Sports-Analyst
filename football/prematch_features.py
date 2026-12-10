"""League-only pre-match features computed from strictly earlier fixtures."""

from bisect import bisect_left
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import timedelta
from itertools import groupby
from math import log1p
from statistics import mean

from backtest_openfootball import elo_distribution, elo_ratings
from backtest_penaltyblog import WINDOW

FORM_NAMES = (
    "goals_for_5", "goals_against_5", "points_5", "opponent_adjusted_margin_5",
    "goals_for_10", "goals_against_10", "points_10", "opponent_adjusted_margin_10",
    "goal_margin_change_5_vs_previous_5", "venue_goals_for_5", "venue_goals_against_5",
)
SCHEDULE_NAMES = ("log_rest_days_capped_60", "matches_last_14_days", "matches_last_28_days",
                  "switch_from_last_venue", "venue_switches_last_5", "away_run_capped_5")
CONTEXT_ELO = (20, 50, 0.6)


@dataclass(frozen=True)
class PriorMatch:
    day: object
    home: bool
    goals_for: int
    goals_against: int
    points: int
    adjusted_margin: float


def form(team_rows, home):
    last_10 = team_rows[-10:]
    if len(last_10) < 10:
        raise ValueError("Form experiment requires ten prior league matches")
    last_5 = last_10[-5:]
    values = []
    for block in (last_5, last_10):
        for attribute in ("goals_for", "goals_against", "points", "adjusted_margin"):
            values.append(mean(getattr(row, attribute) for row in block))
    margin_change = mean(row.goals_for - row.goals_against for row in last_5) - mean(
        row.goals_for - row.goals_against for row in last_10[:5]
    )
    venue = [row for row in team_rows if row.home == home][-5:]
    if not venue:
        raise ValueError("Missing venue history")
    return (*values, margin_change, mean(row.goals_for for row in venue),
            mean(row.goals_against for row in venue))


def schedule(team_rows, day, home):
    if not team_rows or team_rows[-1].day >= day:
        raise ValueError("Schedule requires strictly earlier league dates")
    last_5 = team_rows[-5:]
    rest = min((day - team_rows[-1].day).days, 60)
    switches = sum(a.home != b.home for a, b in zip(last_5, last_5[1:]))
    consecutive_away = 0
    for row in reversed(last_5):
        if row.home:
            break
        consecutive_away += 1
    count_14, count_28 = (sum((day - row.day).days <= horizon for row in team_rows) for horizon in (14, 28))
    return log1p(rest), count_14, count_28, float(last_5[-1].home != home), switches, consecutive_away


def build_features(matches, target_ids, group):
    """Freeze day snapshots, then admit that day's results after feature construction."""
    if group not in ("A", "C"):
        raise ValueError(f"No admitted input data for group {group}")
    ordered = sorted(matches, key=lambda m: (m.day, m.match_id))
    days = [m.day for m in ordered]
    histories = defaultdict(deque)
    features, audit = {}, {}
    processed = 0
    for day, fixtures in groupby(ordered, key=lambda m: m.day):
        batch = list(fixtures)
        lower = day - timedelta(days=WINDOW)
        for match in batch:
            if match.match_id not in target_ids:
                continue
            values, last_dates = [], []
            for team, is_home in ((match.home, True), (match.away, False)):
                prior = histories[team]
                while prior and prior[0].day < lower:
                    prior.popleft()
                rows = list(prior)
                if len(rows) < 10 or rows[-1].day >= day:
                    raise ValueError(f"Target lacks valid earlier history: {match.match_id}")
                values.append(form(rows, is_home) if group == "A" else schedule(rows, day, is_home))
                last_dates.append(rows[-1].day)
            # Use home-minus-away features on a common, signed scale.
            features[match.match_id] = tuple(a - b for a, b in zip(*values, strict=True))
            audit[match.match_id] = max(last_dates)
        if len(features) == len(target_ids):
            break
        ratings = {}
        if group == "A":
            start = bisect_left(days, lower, hi=processed)
            ratings = elo_ratings(ordered[start:processed], *CONTEXT_ELO)
        for match in batch:
            margin = match.hg - match.ag
            adjusted = 0.0
            if group == "A":
                home, _, away = elo_distribution(ratings.get(match.home, 1500), ratings.get(match.away, 1500),
                                                 CONTEXT_ELO[1], CONTEXT_ELO[2])
                adjusted = margin - 2 * (home - away)
            histories[match.home].append(PriorMatch(day, True, match.hg, match.ag,
                                                   3 if margin > 0 else 1 if margin == 0 else 0, adjusted))
            histories[match.away].append(PriorMatch(day, False, match.ag, match.hg,
                                                   3 if margin < 0 else 1 if margin == 0 else 0, -adjusted))
        processed += len(batch)
    if set(features) != set(target_ids):
        raise ValueError("Missing targets while constructing snapshots")
    return features, audit
