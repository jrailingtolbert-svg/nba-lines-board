# PULSE NFL EPA Ridge v1

This is a fresh, sportsbook-price-blind NFL team forecasting model. The separate play-by-play simulator and player prop workflows are not this model.

## Data and run

- [nflverse/nflfastR play-by-play releases](https://github.com/nflverse/nflverse-data/releases/tag/pbp): 2015–26, one distinct play ID per game. Raw columns used: type, QB dropback, possession/defense team, EPA, pre-snap possession-team win probability, quarter.
- [nflverse schedule data](https://github.com/nflverse/nfldata/blob/master/data/games.csv): dates, team IDs, site, rest, division, fixed indoor roof and final scores. Schedule odds columns are not read. Published data provenance includes SHA-256s, coverage, and an explicit as-of time.
- nflverse data attribution: [nflverse contributors](https://github.com/nflverse), broadly CC BY 4.0 for the datasets used here. The released PBP is derived from league data and from nflfastR models; nothing here is a fresh fit of the EPA model itself.

Run (Python 3.11+):

```sh
python -m pip install -r requirements.txt
OPENBLAS_NUM_THREADS=1 python nfl_epa.py --fetch --out forecasts.json
python -m unittest -v test_nfl_epa
# Optional: --asof 2026-12-08T18:55:00Z --sharp-closes sharp.csv --replay replay.json
```

Do not publish cache/ or replay.json by default. First run downloads about 244 MB; historical files are reused and 2026 plus the schedule refresh with `--fetch`. `--out` is the compact board input and includes the active season schedule for games with a known future kickoff, final scores, and historical test metrics. A new run replaces the projection snapshot; it is not a forecast archive. The JSON source hashes freeze exactly which provider data were used on each run.

## Features

Point-in-time offense and defense EPA/play and positive-EPA success rate, separated by dropback versus designed rush (scrambles count as dropbacks). Non-run/pass plays are excluded; fourth-quarter plays with known pre-snap WP outside 5–95% are excluded. Missing WP does not independently discard the play. EPA is capped at ±7 to limit outliers. Each team has an exponentially decayed per-game profile (five-game half-life) with 2.5-game fixed neutral priors (0 EPA, 45% success rate) and 50% year-to-year retention. Explicit no-same-Eastern-day update avoids relying on actual final timestamps. Advantages are formed using opponent defense and offensive differences; the model does not independently estimate a schedule-strength-adjusted EPA on each play. Schedule rest, home/neutral field, division, and fixed-dome status supplement the four unit EPA profiles. No weather, injury, lineup/replacement or travel modifiers are used in this initial team fit.

Ridge with standardized features and fixed alpha=40 jointly estimates home point margin and total. Production coefficients use completed 2015–25 games; only ratings carry forward into 2026. Later-week forecasts use current team ratings, so they are provisional. Probability uses the forward residual RMSE and an empirical training tie rate. Gaussian margin and total intervals cover an approximate 10th–90th percentile. The optional `model_scenarios` field bootstraps 5,000 paired margin/total prediction errors from completed training seasons; it is an uncertainty view on this ridge model, not the independent play-by-play simulator. Rounding the paired score scenarios can overproduce exact ties. The 2015–23 coefficients predict 2024–25 without changing coefficients on the holdout; the rolling team profile does update with games from strictly earlier dates, as in production. Public-provider releases can contain retrospective stat corrections; this replay does not recover original feed-version lag.

## Sharp closing-line comparison

`--sharp-closes sharp.csv` is optional. Rows need these fields:

```text
game_id,book,market,side,line,american,quote_time_utc,observed_at_utc,is_official_close,phase
```

Allowlisted books: Pinnacle, Circa, Bookmaker. Markets: `moneyline`, `spread`, `total`; sides `home`/`away` or `over`/`under`. A moneyline has no line number, spreads must be inverses, and total sides must share a threshold. Only same-time, two-way declared closing quotes that specify a pregame phase and are observed before kickoff count. Devig proportionally; model and book use exactly the same non-push outcomes, by book and market. The current dataset does not contain a usable sharp-book closing archive; this is reported as unavailable. Scores against actual results alone do not prove an edge over the market. No unlabeled consensus prices substitute for a sharp book. No picks or wagers are generated.
