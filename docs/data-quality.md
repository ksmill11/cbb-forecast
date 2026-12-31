# Data quality report

Generated 2026-12-31 01:47 UTC by `python -m pipeline build`. A season is named by the year it ends in.

## Problems that must be fixed
None.

## Sources missing or out of date
- 2015: torvik: https://barttorvik.com/timemachine/bundles/2015_team_results_daily.zip: 403 Client Error: Forbidden for url: https://barttorvik.com/timemachine/bundles/2015_team_results_daily.zip
- 2016: torvik: https://barttorvik.com/timemachine/bundles/2016_team_results_daily.zip: 403 Client Error: Forbidden for url: https://barttorvik.com/timemachine/bundles/2016_team_results_daily.zip
- 2017: torvik: https://barttorvik.com/timemachine/bundles/2017_team_results_daily.zip: 403 Client Error: Forbidden for url: https://barttorvik.com/timemachine/bundles/2017_team_results_daily.zip
- 2018: torvik: https://barttorvik.com/timemachine/bundles/2018_team_results_daily.zip: 403 Client Error: Forbidden for url: https://barttorvik.com/timemachine/bundles/2018_team_results_daily.zip
- 2019: torvik: https://barttorvik.com/timemachine/bundles/2019_team_results_daily.zip: 403 Client Error: Forbidden for url: https://barttorvik.com/timemachine/bundles/2019_team_results_daily.zip
- 2020: torvik: https://barttorvik.com/timemachine/bundles/2020_team_results_daily.zip: 403 Client Error: Forbidden for url: https://barttorvik.com/timemachine/bundles/2020_team_results_daily.zip
- 2021: torvik: https://barttorvik.com/timemachine/bundles/2021_team_results_daily.zip: 403 Client Error: Forbidden for url: https://barttorvik.com/timemachine/bundles/2021_team_results_daily.zip
- 2022: torvik: https://barttorvik.com/timemachine/bundles/2022_team_results_daily.zip: 403 Client Error: Forbidden for url: https://barttorvik.com/timemachine/bundles/2022_team_results_daily.zip
- 2023: torvik: https://barttorvik.com/timemachine/bundles/2023_team_results_daily.zip: 403 Client Error: Forbidden for url: https://barttorvik.com/timemachine/bundles/2023_team_results_daily.zip
- 2024: torvik: https://barttorvik.com/timemachine/bundles/2024_team_results_daily.zip: 403 Client Error: Forbidden for url: https://barttorvik.com/timemachine/bundles/2024_team_results_daily.zip
- 2025: torvik: https://barttorvik.com/timemachine/bundles/2025_team_results_daily.zip: 403 Client Error: Forbidden for url: https://barttorvik.com/timemachine/bundles/2025_team_results_daily.zip
- 2026: torvik: https://barttorvik.com/timemachine/bundles/2026_team_results_daily.zip: 403 Client Error: Forbidden for url: https://barttorvik.com/timemachine/bundles/2026_team_results_daily.zip
- 2027: torvik: https://barttorvik.com/timemachine/bundles/2027_team_results_daily.zip: 403 Client Error: Forbidden for url: https://barttorvik.com/timemachine/bundles/2027_team_results_daily.zip

## Rows left out on purpose
- 2027: games with teams still to be decided: 75

## Rows added from a second source
- 2016: games missing from the bulk files: 47
- 2017: games missing from the bulk files: 4

## Games
| season | teams | finished | d1_vs_d1 | neutral | overtime | not_played | no_team_box | no_player_box |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2015 | 351 | 5932 | 5499 | 640 | 357 | 0 | 5 | 2 |
| 2016 | 351 | 5940 | 5516 | 663 | 342 | 0 | 59 | 56 |
| 2017 | 351 | 5964 | 5525 | 655 | 342 | 0 | 42 | 43 |
| 2018 | 351 | 6003 | 5540 | 680 | 367 | 0 | 1 | 1 |
| 2019 | 353 | 6049 | 5603 | 665 | 349 | 0 | 2 | 2 |
| 2020 | 353 | 5767 | 5328 | 459 | 301 | 0 | 10 | 1 |
| 2021 | 356 | 4285 | 3944 | 502 | 220 | 0 | 2 | 0 |
| 2022 | 358 | 5966 | 5475 | 694 | 320 | 10 | 1 | 1 |
| 2023 | 363 | 6222 | 5715 | 769 | 361 | 39 | 2 | 1 |
| 2024 | 362 | 6243 | 5726 | 746 | 346 | 6 | 3 | 2 |
| 2025 | 364 | 6292 | 5764 | 747 | 325 | 7 | 7 | 3 |
| 2026 | 365 | 6300 | 5752 | 708 | 327 | 18 | 1 | 0 |
| 2027 | 365 | 2873 | 2300 | 366 | 120 | 7 | 1 | 0 |

## Do the box scores add up?
Counts of team-games. Two per game.

| season | team_games | score_differs | shots_do_not_add_up | missing_stats | player_points_differ | minutes_off_by_5+ |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2015 | 11854 | 0 | 13 | 0 | 20 | 20 |
| 2016 | 11762 | 0 | 9 | 0 | 11 | 9 |
| 2017 | 11844 | 0 | 11 | 0 | 16 | 19 |
| 2018 | 12004 | 0 | 6 | 0 | 10 | 12 |
| 2019 | 12094 | 0 | 4 | 0 | 6 | 43 |
| 2020 | 11514 | 0 | 4 | 0 | 19 | 17 |
| 2021 | 8566 | 0 | 3 | 0 | 11 | 20 |
| 2022 | 11930 | 0 | 10 | 0 | 4 | 5 |
| 2023 | 12440 | 0 | 6 | 0 | 12 | 4 |
| 2024 | 12480 | 0 | 3 | 0 | 18 | 17 |
| 2025 | 12570 | 0 | 14 | 0 | 21 | 8 |
| 2026 | 12598 | 0 | 12 | 0 | 14 | 6 |
| 2027 | 5744 | 0 | 5 | 0 | 5 | 1 |

## Betting lines (benchmark only, never a model input)
Division I games. Errors are average points missed by the median line.

| season | d1_games | with_spread_% | spread_error | total_error | favourite_won_% |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2015 | 5499 | 72.5 | 8.19 | 13.2 | 73.4 |
| 2016 | 5516 | 72.4 | 8.37 | 13.52 | 74 |
| 2017 | 5525 | 61 | 8.68 | 13.2 | 73.4 |
| 2018 | 5540 | 61.6 | 8.73 | 13.49 | 74.2 |
| 2019 | 5603 | 87.1 | 8.75 | 13.32 | 74.3 |
| 2020 | 5328 | 91.4 | 8.67 | 13.13 | 73.7 |
| 2021 | 3944 | 87.4 | 9.05 | 13.11 | 72.1 |
| 2022 | 5475 | 87.1 | 8.62 | 12.94 | 73.9 |
| 2023 | 5715 | 86.6 | 8.75 | 12.95 | 73.3 |
| 2024 | 5726 | 92.6 | 8.87 | 12.9 | 72.9 |
| 2025 | 5764 | 94.3 | 8.74 | 12.67 | 73.9 |
| 2026 | 5752 | 87.8 | 8.92 | 13.37 | 73.3 |
| 2027 | 2300 | 99.6 | 9.35 | 13.13 | 76.1 |

## Torvik rating dates
A rating dated D already includes games on D, so we only use it from D + 1.
Checked by comparing each rating's win-loss record with our own game list.

| index |
| ---: |
