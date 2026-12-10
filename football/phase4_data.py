"""Load auditable Premier League and Championship rows from pinned OpenFootball Git blobs."""

from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import subprocess

from backtest_penaltyblog import Match
from import_openfootball import COMMIT, HASHES, full_time, team_id

COMPANION_COMMIT = "c889666310d4b0197d5e74a3a2d0946b78473fbc"
SEASONS = tuple(f"{year}-{(year + 1) % 100:02}" for year in range(2010, 2026))
JSON_REPO = "https://github.com/openfootball/football.json"
TEXT_REPO = "https://github.com/openfootball/england"
DATE_LINE = re.compile(r"^\s*(Mon|Tue|Wed|Thu|Fri|Sat|Sun) ([A-Za-z]{3}) (\d{1,2})(?: \d{4})?\s*$")
SCORE_LINE = re.compile(r"^\s+(?:\d\d:\d\d\s+)?(.+?)\s+(\d+)-(\d+)(?:\s+\([^)]*\))?\s{2,}(.+?)\s*$")
MONTHS = {name: n for n, name in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
PLAYOFF = re.compile(r"final|play.?off", re.I)


def git_blob(repository, revision, relative):
    result = subprocess.run(["git", "-C", str(repository), "show", f"{revision}:{relative}"],
                            capture_output=True)
    return result.stdout if result.returncode == 0 else None


def pinned_license(repository, revision):
    license_text = git_blob(repository, revision, "LICENSE.md")
    if not license_text or not license_text.startswith(b"CC0 1.0 Universal"):
        raise ValueError(f"Missing CC0 license at {revision}")


def text_rows(data, season):
    results, day = [], None
    first_year = int(season[:4])
    for line in data.decode("utf-8").splitlines():
        header = DATE_LINE.fullmatch(line)
        if header:
            weekday, month, number = header.groups()
            month = MONTHS[month]
            day = date(first_year if month >= 8 else first_year + 1, month, int(number))
            if day.strftime("%a") != weekday:
                raise ValueError(f"Companion weekday conflict: {line}")
        score = SCORE_LINE.fullmatch(line)
        if score:
            home, hg, ag, away = score.groups()
            if day is None:
                raise ValueError(f"Companion fixture has no date: {home}, {away}")
            results.append(dict(date=str(day), team1=home.strip(), team2=away.strip(),
                                score=[int(hg), int(ag)]))
    return results


def companion_dates(data, season):
    rows = text_rows(data, season)
    keyed = {(team_id(m["team1"]), team_id(m["team2"])):
             (date.fromisoformat(m["date"]), tuple(m["score"])) for m in rows}
    if len(keyed) != len(rows):
        raise ValueError(f"Companion has duplicate fixtures: {season}")
    return keyed


def parse_source(data, league, season, companion=None):
    content = json.loads(data)
    name, team_count = {1: ("English Premier League", 20), 2: ("English Championship", 24)}[league]
    if content["name"] != f"{name} {season.replace('-', '/')}":
        raise ValueError(f"Unexpected competition: {content['name']}")
    year = int(season[:4])
    rows, issues, changes = [], Counter(), []
    scheduled, daily_teams, names = set(), Counter(), defaultdict(set)
    home_counts, away_counts = Counter(), Counter()
    for source in content["matches"]:
        if league == 2 and PLAYOFF.search(" ".join(source.get(k) or "" for k in ("round", "stage"))):
            issues["playoffs_excluded"] += 1
            continue
        home, away = team_id(source["team1"]), team_id(source["team2"])
        pair = (home, away)
        names[home].add(source["team1"])
        names[away].add(source["team2"])
        state, hg, ag = full_time(source.get("score"))
        issues[f"score_{state}"] += 1
        if pair in scheduled or home == away:
            issues["duplicate_or_self_fixture"] += 1
            continue
        scheduled.add(pair)
        home_counts[home] += 1
        away_counts[away] += 1
        if state != "complete":
            continue
        raw_date = source["date"]
        day = date.fromisoformat(raw_date)
        if companion is not None:
            repaired, scored = companion[pair]
            if scored != (hg, ag):
                raise ValueError(f"Conflicting full-time score: {league}/{season}/{pair}")
            if repaired != day:
                changes.append(dict(home=home, away=away, json_date=raw_date, used_date=str(repaired)))
            day = repaired
        end = date(year + 1, 8, 1) if season == "2019-20" else date(year + 1, 7, 1)
        if not date(year, 7, 1) <= day < end:
            issues["outside_season"] += 1
        daily_teams.update(((day, home), (day, away)))
        key = hashlib.sha256(f"openfootball:en.{league}:{season}:{home}:{away}".encode()).hexdigest()
        result = "H" if hg > ag else "A" if hg < ag else "D"
        rows.append(Match(key, season, day, raw_date, source.get("time") or "", home, away, hg, ag, result))

    if companion is not None and set(companion) != scheduled:
        raise ValueError(f"Companion fixture keys differ: {league}/{season}")
    repeated = sum(count - 1 for count in daily_teams.values())
    rounds = team_count * (team_count - 1)
    complete = (len(names) == team_count and len(rows) == len(scheduled) == rounds and not repeated
                and all(home_counts[t] == away_counts[t] == team_count - 1 for t in names)
                and not any(issues[k] for k in ("outside_season", "duplicate_or_self_fixture",
                                                "score_missing", "score_invalid")))
    audit = dict(raw_records=len(content["matches"]), regular_fixtures=len(scheduled),
                 complete_full_time=len(rows), teams=len(names), expected_regular_fixtures=rounds,
                 issues=dict(issues), same_day_team_conflicts=repeated, complete=complete,
                 dates_corrected=len(changes), date_corrections=changes)
    if rows:
        audit.update(first_date=str(min(m.day for m in rows)), last_date=str(max(m.day for m in rows)))
    return sorted(rows, key=lambda m: (m.day, m.match_id)), audit, names


def load_extended(json_repository: Path, companion_repository: Path):
    pinned_license(json_repository, COMMIT)
    pinned_license(companion_repository, COMPANION_COMMIT)
    leagues = {league: {} for league in (1, 2)}
    audit = {f"en.{league}": {} for league in leagues}
    aliases = defaultdict(set)
    for season in SEASONS:
        for league in leagues:
            relative = f"{season}/en.{league}.json"
            data = git_blob(json_repository, COMMIT, relative)
            audits = audit[f"en.{league}"]
            source_url = f"{JSON_REPO}/blob/{COMMIT}/{relative}"
            source_commit = COMMIT
            original = data
            if not original and league == 2 and season in ("2016-17", "2017-18"):
                text_path = f"{season}/2-championship.txt"
                original = git_blob(companion_repository, COMPANION_COMMIT, text_path)
                if original:
                    data = json.dumps(dict(name=f"English Championship {season.replace('-', '/')}",
                                           matches=text_rows(original, season)))
                    source_url = f"{TEXT_REPO}/blob/{COMPANION_COMMIT}/{text_path}"
                    source_commit = COMPANION_COMMIT
            if not original:
                raise ValueError(f"Expected pinned file is absent: {relative}")
            digest = hashlib.sha256(original).hexdigest()
            if league == 1 and season in HASHES and HASHES[season] != digest:
                raise ValueError(f"Pinned five-season hash changed: {relative}")
            corroboration, companion_info = None, {}
            if season == "2019-20":
                text_path = f"2019-20/{league}-{'premierleague' if league == 1 else 'championship'}.txt"
                fixed = git_blob(companion_repository, COMPANION_COMMIT, text_path)
                if not fixed:
                    raise ValueError(f"Missing date-audit source: {text_path}")
                corroboration = companion_dates(fixed, season)
                companion_info = dict(url=f"{TEXT_REPO}/blob/{COMPANION_COMMIT}/{text_path}",
                                      sha256=hashlib.sha256(fixed).hexdigest())
            rows, report, names = parse_source(data, league, season, corroboration)
            report.update(available=True, sha256=digest, bytes=len(original),
                          url=source_url, commit=source_commit, companion=companion_info)
            audits[season] = report
            if not report["complete"]:
                raise ValueError(f"Incomplete data / date audit: {relative}: {report['issues']}")
            leagues[league][season] = rows
            for key, variants in names.items():
                aliases[key].update(variants)
    return leagues, dict(json_commit=COMMIT, companion_commit=COMPANION_COMMIT, license="CC0-1.0",
                         leagues=audit, team_aliases={key: sorted(names) for key, names in sorted(aliases.items())})
