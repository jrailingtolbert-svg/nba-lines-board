# Minutes & Roles: initial validation (through December 5, 2026)

Independent experiment; does not replace the market baseline, the original Challenger, or any paper decisions. Confirmed out players are removed from the projected rotation when the injury report is current. Uncertain play and sit cases are conditional, not weighted by guessed availability probabilities. Missing reports and missing data are shown as such.

## Walk-forward tests
Only prior dates were used as inputs; final scores were joined separately. The first 78 of 328 scored games lacked five prior games per team. Scores are points; lower errors and lower Brier are better. The simple baseline averages a team's own scoring and the opponent's points allowed (plus home adjustment). The comparisons here are not a test against bookmaker quotes, nor a comparison against the locked Challenger.

| 250 eligible NBA games | Per-team score MAE | Total MAE | Margin MAE | Home-win Brier |
|---|---:|---:|---:|---:|
| Simple scoring baseline | 9.570 | 15.264 | 10.913 | .21970 |
| Pace and points per possession | 9.547 | 15.244 | 10.942 | .21932 |
| Also paint and outside splits | 9.554 | 15.216 | 10.971 | .22169 |

**Matched 222-game injury test:** a usable status was archived within six hours of the cutoff (20 minutes before tip), and the modeled rotation moved at least one team. Both reports were present in 216. Against the same paint/pace baseline, the uncertain-play case reduced team-score MAE from 9.408 to 9.240, but worsened Brier from .22107 to .22484. The sit case scored 9.307 MAE and .22606 Brier. Neither December 5 Cup quarterfinal had a report inside the strict window, so those games do not validate an injury effect. Only four eligible quarterfinals overall: no generic Cup role-player boost is warranted.

## Data and mechanics
- The current-season play-by-play covers 324 of 329 eligible games, all 30 teams and 490 players at the checkpoint. Paint field-goal totals reconcile for 643 of 648 covered team-games. Free throws, fouls and four-point plays have their own verified denominators. Unclassified fouls are not assumed defensive. Outside includes non-paint twos and threes; free throws are separate.
- Scoring efficiency per used play is a box-score approximation: points per FGA + 0.44 × FTA + turnovers, with a weak prior. Team rates are points per 100 possessions. Active rotations are 240 regulation minutes with individual caps; rest/Cup minutes shifts need enough observed history and are shrunk. Sparse Cup stages do not receive fabricated adjustments.
- Free throws are already reflected in player scoring efficiency. Offensive fouls affect turnovers; do not add foul counts or four-point plays again as raw points. The first version tracks/projects those event rates separately rather than assuming an extra defensive foul adjustment.
- DraftKings scenario prop draws use joint per-minute player stat samples so combination markets preserve within-player relationships. They remain conditional on playing and are not validated estimates of edge.
