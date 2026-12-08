# NFL history and market display

Build the display JSON from public files (standard library):
```
python build_history.py --cache /tmp/pulse-nfl-history --refresh --output data.json
python -m unittest -v
```
Data set: [nflverse schedule/results](https://github.com/nflverse/nfldata/blob/master/data/games.csv) and [nflverse player statistics](https://github.com/nflverse/nflverse-data/releases/tag/stats_player), attributed to nflverse. Team records are regular-season only; neutral venues are omitted from home/away splits. The snapshot carries 2025–26 game and offensive skill-player history; original schedule history starts in 1999.

[Kevbowl's public NFL feed](https://github.com/kevbowl/odds-fetcher/blob/main/odds/nfl.json) supplies current DraftKings and Circa game markets. Require an exact two-side market with matching line, unique team pairing and kickoff, and provider quote timestamp not after observed time. Reject snapshots after kickoff, and sources more than 12 hours old. The quotes are **pregame snapshots, not closing quotes**.

Optional `--prop-archive FILE.json` accepts separately authorized, point-in-time, exact paired prop quotes. An input row carries `event_id, player_id, player, book, market, line, over, under, quote_at, observed_at, phase, source`. Missing is not loss. Historical matching uses stable NFL player ID and game ID, and grades pushes separately. Do not label player stat history or simulated props as recorded prop prices.

## Sources evaluated but not used
- [gcampb41 NFL archive](https://github.com/gcampb41/nfl_data-): sampled the 2024 and 2025 game Parquet and the 2025 props Parquet. Data has anonymous numeric book IDs and processing-style `last_updated` timestamps, with no reliable pregame/native quote or observation timestamp. Raw payloads not redistributed.
- [NFL Market Movement Tracker](https://github.com/bobby-king3/nfl-market-movement-tracker): the repository exposes one historical Week 1 sample; several sampled markets are in progress. The full capture set is not in the repository.
- [Odds API Historical Data Fetcher](https://github.com/hitechlan1001/OddsAPI-Historical-Data-Fetcher) includes export code but no generated archive in the tree.
- nflverse schedules carry market fields, but do not supply named sharp-book provenance and exact quote/observation time. They are not a strict benchmark.
