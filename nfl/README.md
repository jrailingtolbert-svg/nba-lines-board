# PULSE NFL

A separate research section at `/nfl/`. Its datasets and calculations are not NBA inputs. The Pages build reuses the PULSE shell and sunset styles, publishes independent NFL snapshot files, and never uses sportsbook quotes to train the team model.

- **EPA Ridge:** Week-level team forecasts and chronological 2024–25 holdout. Market comparison requires verified named sharp closing prices.
- **Player Prop Challenger:** Bottom-up volume and efficiency simulation; totals are conditional on playing. Sharp prop blending and strict Brier require matching verified prices, not current game quotes.
- **Play-by-play simulator:** Snap state transitions; see its own README for fitted vs. heuristic logic and validation coverage.
- **History and lines:** NFLverse results/player game logs and named pregame quote captures. Unverified prop prices and closing lines are not backfilled. The separate NFL Props Challenger paper ledger can record simulated picks; no real wagers are placed.

Raw data: [nflverse](https://github.com/nflverse), CC BY 4.0 for the used releases; [Odds Fetcher](https://github.com/kevbowl/odds-fetcher) for pregame game-line snapshots. Exact provenance is in the snapshots and pipeline READMEs.

The Pages pipeline assembles `nfl/index.html` from the template and four validated snapshots. Compressed text files in `snapshots/` are transport only; the browser reads normal JSON. Rebuild scripts and tests sit below `model/`, `history/`, `props/`, and `sim/`.

## Pregame quote capture

An independent game-line collector records paired DraftKings and Circa prices with source and observation timestamps. It preserves distinct quote changes without counting repeated polls and stops two minutes before the earlier schedule/relay start. **First observed** and **latest pregame** are not official opens or closes. There is no verified NFL prop feed in this collector; it does not change the sharp-close benchmark or wager.

### Scoreboard, profiles and posted-prop results
- Scoreboard checks the public ESPN scoreboard while the selected game is about to start or active. Event lookup verifies season, kickoff, and exact opponents before fetching that game's details. Unavailable or stale feeds do not get labeled as verified live updates.
- Teams & Players has shareable team/player routes. Roster and individual regular-season stats are from nflverse; listed roster status is not an official gameday availability list. The normal NFL refresh opportunistically updates the two display-only profile snapshots and retains their last successful copies if the source is unavailable. Player portraits are from ESPN and the NFL CDN, with initials when unavailable.
- Player Props includes a separate DraftKings Over/Under History view based only on validated archived two-way pregame quotes matched to independent final stats. The current PropLine sample covers four markets and 16 games; ambiguous thresholds are available in exact-line views but are omitted from pooled records. This is not a modeled hit rate or a paper-pick ledger.

## NFL Challenger paper props

The forward-only paper lane uses unchanged Challenger draws, exact two-way DraftKings app captures, and both teams’ verified game-day inactive reports. A 3-percentage-point edge over break-even and positive expected units are required, with five prior games minimum and an explicitly confirmed QB starter for QB props. Locks are flat one-unit simulations, at most one per player/game/market. No new locks inside two minutes to kickoff and no historical backfill. Archived final player stats settle exact locked lines; confirmed inactives void, and unavailable results are not guessed. The board reports net units by season/week/market. Sharp market blending, EPA Ridge, Snap and NBA remain separate.
