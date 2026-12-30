# Design

**Goal:** predict men's college basketball games one at a time (score, margin, total, win chance)
and player stat lines, publish them on GitHub Pages, and honestly track how good they are.

**Not goals:** stake sizing, parlays, sportsbook links, bracket odds, NET rankings.

## Decisions
- Public repository, free tiers only. No key or raw data is ever committed.
- The ESPN team id and game id are the ids used everywhere.
- Bulk files (SportsDataverse) are the main source. CollegeBasketballData supplies team lists,
  betting lines and the few games the bulk files miss. Torvik supplies dated ratings.
- Only the bulk files are required. If another source fails, the build carries on and reports it.
- Every table that can feed a feature has `as_of`, the first game date it may be used for.
  Results from date D have `as_of` D + 1. So do Torvik ratings dated D, because they already
  include the games played on D.
- Betting lines are a benchmark and never a model input. They are read after the scores are predicted,
  only to suggest spreads whose estimated chance to cover beats break-even (`pipeline/models/cover.py`).
- KenPom has no module yet: its API documentation is only available to buyers.
- NCAA tournament games are predicted like any other neutral-site game.
- Live predictions start being logged at the end of Phase 2.
- The game model is a regularised regression. LightGBM and a blend were tested and did not help.
  Elo and style matchups were tested and dropped. See `docs/backtest.md`.
- Player absences come from box scores (regulars who missed the last game) plus
  `manual/overrides.csv`. RotoWire, MyGameSim and Action Network were checked and their terms
  forbid automated collection, so they are not used. Public conference reports are read where
  allowed (`pipeline/sources/availability.py`).

## Seasons
| Use | Seasons |
|---|---|
| Rating warm-up | 2014-15 |
| Training | 2015-16 to 2023-24 |
| Validation | 2024-25 |
| Final test, used once | 2025-26 |
| Live | 2026-27 |

## Phases
1. Data
2. Game model, backtest and live logging
3. Live site: Today, Game, Ratings, Report card
4. Player model, Players page, threshold slider
5. What-if tool, weekly retraining, polish
