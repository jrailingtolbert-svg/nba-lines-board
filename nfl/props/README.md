# NFL Player Prop Challenger · v0.1

Separate from the NFL EPA/ridge sides and totals model. Uses public nflverse
weekly game-level player histories (2025 and 2026) and the NFL schedule.
Projection-only, conditional on playing. A player appearing here is not a
confirmation of an active roster spot or starting job.

## Run

```sh
python nfl_props.py --games ../history/games.csv \
  --players ../history/players2025.csv ../history/players2026.csv \
  --season 2026 --week 14 --draws 10000 --output forecasts.json
python -m unittest -q
```

Python 3.11+ with pandas and numpy. Data from the nflverse schedule and
player-stat releases. No credentials, no writes to NBA, no selection or
wager execution.

## Distribution

- Exponentially weighted past team pass attempts, carries and targets,
  regressed toward league-wide priors and blended with recent volume
  allowed by the opponent. Residual amounts are drawn jointly to maintain
  typical game-script volume covariance. Team targets never exceed attempts.
- Per-team shared Dirichlet-multinomial allocation by statistic distributes
  volume across recently featured players plus an unassigned share. An
  empirical-Bayes catch rate keeps catches at or below targets. Historical
  yardage efficiency is shrunk toward stat-specific priors; both per-attempt
  and game-level error contribute to the simulation's variance.
- Ten thousand deterministic seeded draws per matchup; P10/P50/P90 and
  mean for seven market types. Candidate and rate history is capped and
  fully pregame. There are no confirmed active-roster, charting/routes,
  official depth-chart, injury redistribution, or timestamped forecast
  wind inputs in this first release.

## Market-prior gate

The optional `--odds` file is a list. Each row must have:
`event_id, player_id, market, line, book, source, phase, verified,
is_main_line, quoted_at, observed_at, over_american, under_american`.
The exact game/player/market/threshold must match; quotes must be genuinely
source-verified, explicitly tagged as main, prematch, and observed after
their provider quote but before kickoff and no later than the model freeze.
At least two distinct sharp books are required (Pinnacle, Circa, Bookmaker).
Both prices must be from the same source observation. Valid closing
benchmarks additionally require `is_close:true, close_verified:true`.
Do not derive any of these flags from price symmetry, a repository commit
time, a daily snapshot or a game-moneyline feed.

The model retains raw Over, Under and Push mass. The shadow blend uses 60%
market / 40% model in log odds, conditional on no push, then preserves the
model push mass. Weight is a research assumption, not a calibrated or
promoted result. A historical blend is evaluated only on exact matched
verified close thresholds with already-available input prices as of the
weekly prediction cutoff. It never ingests a later close as a feature.

## Validation

Expanding point-in-time evaluation on 2026 Weeks 5–13, with every week
frozen before its first kickoff and match-required actual play history.
Measures CRPS and median MAE against the prior-five-same-team-appearance
empirical baseline. Stats source omits some no-action/DNP rows; validation
is conditional on a matched player appearance and not a claim about roster
coverage. Market calibration is separately measured only at a verified sharp
closing threshold, excluding pushes. No eligible sharp prop sample supplied
for this release.
