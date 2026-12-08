# NFL Snap Simulator v0.1

A separate research model, not a score sampler or a selection engine. It simulates an actual sequence of football states; sportsbook lines and odds never enter this engine.

## Reproduce

From the NFL project directory, after generating the EPA model and history data:

```sh
OPENBLAS_NUM_THREADS=1 python sim/engine.py \
  --cache model/cache --model model/forecasts.json --replay model/replay.json \
  --history history/data.json --out sim/forecasts.json --holdout-games 12
(cd sim && python -m unittest -v)
```

Python requirements: NumPy, pandas, pyarrow, scikit-learn. Set `--holdout-games 0` for live-only; increase the option to replay more chronologically held-out games. The seed and trial count are configurable; default is 10,000 per game. Historical analysis does not reuse the output of the live run.

## Methods

- Vectorized snaps track possession, distance to goal, down, yards to gain, quarter and clock, home/away score, and each team's timeouts. End-of-period, halftime, two-minute warning, hurry-up, spikes, kneels, incompletions and late timeouts are explicit state transitions. Regular-season overtime uses one 10-minute period: 2025+ both teams have a possession opportunity unless a defensive score ends the game, or time expires; older sampled seasons use the opening-TD exception. Penalty clock runoffs, exotic plays and onside kicks are not fully modeled.
- League play-calling probabilities are fitted on 2020–2023 regular-season nflverse snaps with logistic regression. Calls depend on down, distance, field position, margin and remaining time; historical team PROE shifts the intercept using previous weeks only, not future plays or a verified offensive-coordinator dataset.
- Fourth-down go rates are smoothed empirical down-distance and field-position strata, with late deficits and field-goal feasibility changing behavior. Field-goal probability is a fitted kick-distance curve. Kicks, touchbacks, simulated starting position, net punts, interceptions, fumbles, major penalty types and safeties are modeled; kickoff/punt returns and some game-state overrides are heuristic. Wind and altitude offsets are not applied without vetted inputs.
- Completed-pass air yards and YAC are sampled jointly from the empirical distribution, preserving zero/negative and explosive outcomes. Rush outcomes are resampled empirically; pass completion, sacks, interception and gain adjustments use pregame offense/defense EPA proxies. The shared clock, game-level team form and player opportunity-share draws correlate teammates' volume and production.
- Targets, carries and quarterback attempts are allocated from Dirichlet-smoothed shares from prior club appearances. This is historical participation, not a verified active depth chart; there are no charting-backed TPRR, coverage, OL win rates, or down-specific personnel identities. Player ranges are unpriced.
- The shared clock and short-gain correction are chosen by a fixed grid on 2020–23 games only; targets are aggregate plays, drives, turnovers, total points and points per drive. No holdout metrics are fed back into tuning.
- Replay reports a diagnostic comparison on evenly spaced 2024–25 games after fitting the league tables on 2020–23. It is not a claim of full historical validation or market calibration. Points per drive is overall points divided by offensive possessions, including unusual points in the numerator. Review sample margins and absolute metrics, not just a league-average match.
- Inputs: [nflverse historical play-by-play](https://github.com/nflverse/nflverse-data), NFL pregame EPA forecasts and nflverse player logs. Rules reference: [NFL Football Operations](https://operations.nfl.com/rules-officiating/2026-nfl-rulebook).
