# CBB Forecast

Forecasts for men's college basketball: game scores and player stat lines, with an honest public
record of how good they are. It also compares each forecast with the betting line. No profit is promised.

**Status:** Phases 1 to 4 are complete: data, game model, backtests, live prediction log, website
and [player stat lines](docs/players.md).

## How good is it?
Average points missed on the final margin (lower is better), for games that have a betting line.
These are backtests, not live results. Full tables: [backtest report](docs/backtest.md).

| Method | 2025-26 final test (5,049 games) |
|---|---:|
| Home team wins | 11.77 |
| Elo | 9.79 |
| My ratings only | 9.10 |
| **The model** | **9.01** |
| Last recorded betting line | 8.92 |

- **The line is better than the model.** An earlier version of this page showed a near-tie. That was
  wrong: the source lists some neutral-site spreads backwards in 2025-26 and several older seasons.
  Neutral-site spreads from those seasons are now left out.
- It picked the winner in 72.7% of all 5,752 games that season.
- Its total-points error was 13.63, worse than the line's 13.43.
- Rosters and Torvik ratings for past seasons were downloaded afterwards and may carry hindsight.

Live predictions are logged before tip-off in [`predictions/`](predictions) and never edited.
Each prediction is saved with the betting line at that moment, and flagged when the two are 2+
points apart. Spreads where the model's estimated chance to cover beats break-even become
[suggestions](docs/suggestions.md), each graded at the line it was made at ([live results](docs/live-results.md)). They are not a proven
edge: against the last recorded line, the same rule went 174-185
in 2026-27 through December 29, which loses money, and it loses a little over the last four seasons.
Season-by-season results against the lines are in [docs/betting.md](docs/betting.md)
(`python -m pipeline betting`). Lines only choose suggestions; they never change predicted scores.
Games against teams outside Division I are not predicted.

## Paper test of opening lines
In past tests the suggestions only made money at opening lines. [This test](docs/opening-lines.md)
checks whether that is real and whether those prices last long enough to use. Its rules were fixed
before it began.

## Keeping up with the season
Team ratings, form and missing players update every day. Every Tuesday the model also relearns how
much each input matters, with this season's games counting most. It is replaced only if relearning
has beaten the opening-day model so far this season, and only if every test passes. Each decision is
recorded in [model/history.jsonl](model/history.jsonl).

## Kalshi
Each game page has a box where you type in the spread and price you see on Kalshi. It shows the
chance, the break-even point after Kalshi's general fee, and whether the price is worth it. What you
type stays on your device. Kalshi's prices are not collected here because its
[developer agreement](https://kalshi-public-docs.s3.amazonaws.com/Kalshi-Developer-Agreement.pdf)
(section 3.1) forbids sharing them, and this site and its log are public. Suggestions and the profit
page use sportsbook lines at -110.

## Run it on your computer
You need [Python 3.12](https://www.python.org/downloads/) and [Git](https://git-scm.com/downloads).
Open a terminal in this folder, then run these one at a time.

1. Make a private space for this project's packages:
   ```bash
   python3.12 -m venv .venv
   ```
2. Switch it on (Mac or Linux):
   ```bash
   source .venv/bin/activate
   ```
   On Windows use `.venv\Scripts\activate` instead.
3. Install:
   ```bash
   pip install -e ".[dev]"
   ```
4. Copy `.env.example` to a new file named `.env` and paste in your key (see below).
5. Download the data and build the tables. The first run fetches every season; later runs only
   refresh the current one:
   ```bash
   python -m pipeline build
   ```
6. Calculate features (a few minutes) and rerun the backtest:
   ```bash
   python -m pipeline features
   ```
   ```bash
   python -m pipeline backtest
   ```
7. Log predictions for games that have not started:
   ```bash
   python -m pipeline predict
   ```
8. Run the tests:
   ```bash
   pytest
   ```

To see how many API calls you have used, run `python -m pipeline budget`.

## Getting the API key
1. Go to <https://collegebasketballdata.com/key> and enter your email.
2. The key arrives by email. Put it in `.env`, never in any other file or in a chat.

The free tier allows 1,000 calls a month, shared with CollegeFootballData. This project stops
itself at 800. A full rebuild from nothing uses about 330.

## Adding the key to GitHub
1. Open the repository on GitHub and choose **Settings**.
2. Choose **Secrets and variables**, then **Actions**.
3. Choose **New repository secret**. Name it `CBBD_API_KEY`, paste the key and save.

## Turning on GitHub Pages
1. On GitHub, open **Settings**, then **Pages**.
2. Under **Build and deployment**, set **Source** to **GitHub Actions**.
3. Open **Actions**, choose **Daily update**, then **Run workflow**.

The site appears at `https://<owner>.github.io/cbb-forecast/` and updates after every run.

## Working on the website
```bash
python -m pipeline site
```
```bash
cd web && npm install && npm run dev
```

## Where things run
- `scripts/predict.sh` makes the predictions and, on Tuesdays, relearns. It runs outside GitHub,
  because Torvik's site refuses GitHub's servers.
- GitHub Actions records results, checks lines and publishes the website. It never logs predictions,
  because it may hold an old copy of Torvik's ratings.

## When a source is missing
If a source the model relies on cannot be read, no new predictions are made. The last good ones stay
in use and the run shows a warning. This was added after the run of 2026-12-30 23:33 UTC, when
Torvik's site refused GitHub's servers and that run's predictions were made without his ratings.
They stay in the log, and their suggestions still count in the live record. Each game's official
prediction is the last one made before tip-off with every input present.

## Who is available
Each prediction run reads the public availability reports of the Sun Belt, Missouri Valley and
Mountain West (conference games only) and treats a listed player as in or out. The reports are not
stored in this repository. Other conferences are not read, because their terms forbid it or their
sites refuse automated requests. If a report cannot be read, the run continues without it and shows
a warning.

## Marking a player as out
Your own entries always win over a conference report.

Add a line to `manual/overrides.csv`. The status can be `out`, `doubtful`, `questionable` or
`available`:
```
2027-01-15,Duke,Player Name,out,ankle,2027-01-14
```

Use what teams or conferences announce. Do not copy entries from sites whose terms forbid it
(RotoWire, for example). Without any entries, the model still notices regular players who missed
their team's last game.

## If a team name is not recognised
The build stops and names the team. Add it to `manual/team_aliases.csv` with the team's id from
`reference/teams.csv`, then run `python -m pipeline teams`.

## Data credits
- [SportsDataverse](https://sportsdataverse.org) (hoopR), CC BY 4.0
- [CollegeBasketballData.com](https://collegebasketballdata.com)
- [Bart Torvik](https://barttorvik.com)
- City locations: [GeoNames](https://www.geonames.org), CC BY 4.0
- Elevation: [Terrain Tiles on AWS](https://registry.opendata.aws/terrain-tiles/)

Raw data from these sources is not included in this repository.
