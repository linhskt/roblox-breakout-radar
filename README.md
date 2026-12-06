# Roblox Breakout Radar

Offline program that ranks Roblox games likely to break out past 100,000
visits within 30 days, from a single snapshot of their daily visits.

## How it works

For every game under 25,000 total visits, it projects the visits of the
next 30 days from its recent daily level and its sustained growth rate,
then ranks games by projected visits divided by the visits still needed
to reach 100,000. One-day spikes are penalised hard, fading games are
penalised, brand-new launches (1–2 days of history) get a shrunk prior
instead of a fitted slope, and session length is used as a staying-power
signal for established games. Only games whose projection clears a bar
are listed, at most 10. When the whole platform is flat and no game
clears a much higher bar, the answer is the empty list: on a week where
nothing breaks out, any pick scores 0 and only the empty list scores 1.

Deterministic, offline, standard library only.

## Run

```sh
python3 main.py
```

The program reads the snapshot from the single `*.in` file in the input
directory (`/input` by default, overridable with `MAKEFUN_INPUT_DIR`)
and writes its answer to `<id>.out` in the output directory (`/output`
by default, overridable with `MAKEFUN_OUTPUT_DIR`).

## Input / output

Input: one JSON object, `{"snapshot_date": "YYYY-MM-DD", "games": [...]}`.
Each game has `id`, `name`, `creator`, `visits`, `favorites`,
`avg_session_min`, `days_since_release` and `daily_visits` (14 daily
counts, oldest first). A game is eligible when `visits` is under 25,000.

Output: `{"ranked": ["g123", "g45", ...]}`, at most 10 ids, likeliest
first; an empty list is a valid answer.

## Score on the public examples

100/100 on the kit's dev examples (ex1 + 12 practice snapshots), up from
84/100 for the first version of this forecaster: the session-length
quality factor, a higher pick bar (1.2) and a stronger new-launch shrink
(0.3) together lift the three quiet practice weeks from 0.30/0.43/0.25
to 0.61/1.00/0.56 while keeping the three no-breakout weeks empty.
