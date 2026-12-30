# CBB Forecast

Forecasts for men's college basketball: game scores and player stat lines, with an honest public
record of how good they are. This is an analytics project, not betting advice.

**Status:** Phase 1 (data) is complete. There is no model or website yet, so there is no
performance to report. See the [data quality report](docs/data-quality.md) and the
[design](docs/design.md).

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
6. Run the tests:
   ```bash
   pytest
   ```

To see how many API calls you have used, run `python -m pipeline budget`.

## Getting the API key
1. Go to <https://collegebasketballdata.com/key> and enter your email.
2. The key arrives by email. Put it in `.env`, never in any other file or in a chat.

The free tier allows 1,000 calls a month, shared with CollegeFootballData. This project stops
itself at 800. A full rebuild from nothing uses about 300.

## Adding the key to GitHub
1. Open the repository on GitHub and choose **Settings**.
2. Choose **Secrets and variables**, then **Actions**.
3. Choose **New repository secret**. Name it `CBBD_API_KEY`, paste the key and save.

## Turning on GitHub Pages
There is nothing to publish until Phase 3. The steps will be added here then.

## Marking a player as out
Add a line to `manual/overrides.csv`. The status can be `out`, `doubtful`, `questionable` or
`available`:
```
2027-01-15,Duke,Player Name,out,ankle,2027-01-14
```

## If a team name is not recognised
The build stops and names the team. Add it to `manual/team_aliases.csv` with the team's id from
`reference/teams.csv`, then run `python -m pipeline teams`.

## Data credits
- [SportsDataverse](https://sportsdataverse.org) (hoopR), CC BY 4.0
- [CollegeBasketballData.com](https://collegebasketballdata.com)
- [Bart Torvik](https://barttorvik.com)

Raw data from these sources is not included in this repository.
