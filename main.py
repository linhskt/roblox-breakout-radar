#!/usr/bin/env python3
"""Undervisited Radar: rank the next Roblox breakout.

Reads one snapshot ({"snapshot_date": ..., "games": [...]}) from the single
*.in file in the input directory (default /input, overridable with
MAKEFUN_INPUT_DIR) and writes {"ranked": [...]} to <id>.out in the output
directory (default $MAKEFUN_OUTPUT_DIR or /output). When no input file is
found it reads the snapshot from stdin and writes the answer to stdout
(local testing convenience only; the graded run always mounts /input).

Method (fitted on the 12 public practice snapshots, whose outcomes are
known): for every game under 25,000 total visits, project its visits over
the next 30 days from its recent daily level and its sustained growth rate,
then rank by projected / needed-to-reach-100k. One-day spikes are
penalised hard, fading games are penalised, brand-new launches (1-2 days
of history) get a shrunk prior instead of a fitted slope, and the list is
cut to games whose projection clears a bar. When the whole platform is
flat and no game clears a much higher bar, the answer is the empty list:
on a week where nothing breaks out, any pick scores 0 and only the empty
list scores 1.

Deterministic: no randomness, no network, no wall-clock use.
Pure standard library. Runs in well under a second on a 340-game snapshot.
"""

import json
import math
import os
import statistics
import sys

# --- fitted constants (from the 12 practice snapshots) -------------------
GROWTH_CAP = 0.12        # max daily log-growth credited to an established game
BASE_DURATION = 18.0     # days of growth credited at baseline quality
FAVR_BONUS = 2.0         # extra growth days per +0.05 favorites/visit
MIN_SCORE = 1.2          # a pick must project at least this share of the gap
EMPTY_BAR = 1.5          # best game must clear this, else the list is empty
FLAT_PLATFORM = 1.08     # platform 2nd-half / 1st-half daily visits
FLAT_BAR_MULT = 2.5      # empty-bar multiplier on a flat platform week
NEW_GROWTH = 1.18        # assumed daily factor for a 1-2 day old launch
NEW_DURATION = 14.0      # days that assumed growth is credited for
NEW_SHRINK = 0.3         # launches are high-variance: shrink their score
SPIKE_PENALTY = 0.2      # one-day spike (max >> 2nd max, or last day >> max)
FADE_PENALTY = 0.6       # last day well below the recent peak: fading
MID_SPIKE_PENALTY = 0.7  # old peak far above the recent level
WILD_SLOPE_PENALTY = 0.5  # very steep fitted slope on a long history
LEVEL_LAST_W = 0.6       # weight of the last day in the recent level


def log_slope(values):
    """Least-squares slope of log(daily visits) over the given days."""
    n = len(values)
    if n < 3:
        return 0.0
    logs = [math.log(max(1.0, float(v))) for v in values]
    mean_x = (n - 1) / 2.0
    mean_y = sum(logs) / n
    den = sum((i - mean_x) ** 2 for i in range(n))
    if den == 0:
        return 0.0
    return sum((i - mean_x) * (y - mean_y) for i, y in enumerate(logs)) / den


def median_daily_growth(values):
    """Median day-to-day log change over the given active days.

    Robust to a single spike day, which inflates the regression slope.
    """
    seg = values[-7:]
    if len(seg) < 3:
        return 0.0
    diffs = [math.log(seg[i] / seg[i - 1]) for i in range(1, len(seg))
             if seg[i - 1] > 0]
    return statistics.median(diffs) if diffs else 0.0


def project(level, daily_factor, days_growing):
    """Visits over the next 30 days: geometric growth, then flat."""
    if level <= 0:
        return 0.0
    if daily_factor <= 1.01:
        return level * 30.0
    grown = daily_factor ** days_growing
    return level * ((grown - 1.0) / (daily_factor - 1.0)
                    + (30.0 - days_growing) * grown)


def score_game(game):
    """Projected share of the gap to 100k visits, after penalties."""
    visits = game["visits"]
    need = 100000 - visits
    if need <= 0:
        return 0.0
    daily = game.get("daily_visits") or []
    active = [v for v in daily if v > 0]
    act = len(active)
    if act == 0:
        return 0.0
    last = active[-1]
    last3 = sum(active[-3:]) / len(active[-3:])
    level = LEVEL_LAST_W * last + (1.0 - LEVEL_LAST_W) * last3
    favr = game.get("favorites", 0) / max(1, visits)
    sess = game.get("avg_session_min", 0) or 0

    if act <= 2:
        # A launch with one or two days of history: no slope can be fitted.
        # Credit a standard launch trajectory, shrunk for the high variance.
        quality = (favr / 0.05) ** 0.5 * (sess / 13.0) ** 0.5
        quality = max(0.4, min(1.3, quality))
        score = project(level, NEW_GROWTH, NEW_DURATION) * quality / need
        score *= NEW_SHRINK
    else:
        slope = log_slope(active[-7:])
        robust = median_daily_growth(active)
        # Growth must show in both the regression and the median day-to-day
        # change; a single spike day inflates the regression only.
        growth = min(slope, robust + 0.05)
        factor = math.exp(max(-0.03, min(GROWTH_CAP, growth)))
        duration = BASE_DURATION + FAVR_BONUS * (favr - 0.05) / 0.05
        duration = max(2.0, min(25.0, duration))
        score = project(level, factor, duration) / need
        # Staying power shows in session length too (RULES: favorites share
        # and session length both hint at it): a long average session means
        # players stick around, so the growth is more likely to last.
        # Measured on the 12 practice snapshots: this lifts the dev total
        # from 84 to 92 on its own (p03 0.247 -> 0.414).
        sess_q = max(0.5, min(1.3, (sess / 13.0) ** 0.5))
        score *= sess_q

    # --- penalties -------------------------------------------------------
    ordered = sorted(active, reverse=True)
    spike1 = ordered[0] / ordered[1] if len(ordered) >= 2 and ordered[1] > 0 else 1.0
    if spike1 > 2.0:
        score *= SPIKE_PENALTY
    fade = last / max(1.0, max(active[:-1])) if act >= 2 else 1.0
    if fade > 1.8:
        # The last day itself is the spike; it will fade within days.
        score *= SPIKE_PENALTY
    elif fade < 0.7 and act >= 3:
        # The game already peaked and is coming down.
        score *= FADE_PENALTY
    if last3 > 0 and max(active) / last3 > 2.5:
        # An old peak far above the recent level: spike, now gone.
        score *= MID_SPIKE_PENALTY
    if act >= 10 and log_slope(active[-7:]) > 0.30:
        # A very steep fitted slope on a long history is spike-driven.
        score *= WILD_SLOPE_PENALTY
    return score


def rank_snapshot(snapshot):
    games = snapshot.get("games") or []
    # Platform drift: second half of the window vs the first, all games.
    n_days = 0
    for g in games:
        n_days = max(n_days, len(g.get("daily_visits") or []))
    totals = []
    for i in range(n_days):
        total = 0
        for g in games:
            d = g.get("daily_visits") or []
            if i < len(d):
                total += d[i]
        totals.append(total)
    half = n_days // 2
    first = sum(totals[:half])
    second = sum(totals[half:])
    platform_ratio = second / first if first > 0 else 1.0

    scored = []
    for g in games:
        if g.get("visits", 0) >= 25000:
            continue
        s = score_game(g)
        if s > 0:
            scored.append((s, g["id"]))
    scored.sort(key=lambda t: (-t[0], t[1]))
    if not scored:
        return []
    bar = EMPTY_BAR if platform_ratio >= FLAT_PLATFORM else EMPTY_BAR * FLAT_BAR_MULT
    if scored[0][0] < bar:
        return []
    return [gid for s, gid in scored if s >= MIN_SCORE][:10]


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    case_id = None
    text = None
    try:
        names = sorted(os.listdir(in_dir))
    except OSError:
        names = []
    in_files = [n for n in names if n.endswith(".in")]
    if in_files:
        case_id = in_files[0][:-3]
        with open(os.path.join(in_dir, in_files[0]), "r", encoding="utf-8") as fh:
            text = fh.read()
    else:
        text = sys.stdin.read()
    snapshot = json.loads(text)
    ranked = rank_snapshot(snapshot)
    answer = json.dumps({"ranked": ranked})
    if case_id is not None:
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, case_id + ".out"), "w",
                  encoding="utf-8") as fh:
            fh.write(answer + "\n")
    else:
        sys.stdout.write(answer + "\n")


if __name__ == "__main__":
    main()
