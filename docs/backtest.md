# Backtest report

Generated 2026-12-30 22:50 UTC. Division I games only. Every season is predicted by a model trained only on earlier seasons, using only what was known before each game's date. **These are backtests, not live results.**

## Validation: 2024-25
All games:

| method | games | log_loss | brier | picked_winner_% | margin_error | total_error |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Home team wins | 5764 | 0.6545 | 0.231 | 61.45 | 11.3949 | 14.5556 |
| Elo | 5764 | 0.5448 | 0.184 | 71.65 | 9.5297 | nan |
| My ratings only | 5764 | 0.5203 | 0.1765 | 72.59 | 8.975 | 12.9346 |
| The model without Torvik | 5764 | 0.5173 | 0.1751 | 72.68 | 8.9072 | 12.8475 |
| The model | 5764 | 0.5147 | 0.174 | 73.42 | 8.8741 | 12.8229 |

Only games that also have a betting line:

| method | games | log_loss | brier | picked_winner_% | margin_error | total_error |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Home team wins | 5436 | 0.6538 | 0.2306 | 61.44 | 11.4245 | 14.5721 |
| Elo | 5436 | 0.541 | 0.1825 | 71.91 | 9.4989 | nan |
| My ratings only | 5436 | 0.5157 | 0.1748 | 72.83 | 8.9305 | 12.9528 |
| The model without Torvik | 5436 | 0.5129 | 0.1735 | 72.85 | 8.861 | 12.8661 |
| The model | 5436 | 0.51 | 0.1723 | 73.6 | 8.8265 | 12.8402 |
| Closing line | 5436 | 0.5073 | 0.1712 | 73.93 | 8.7421 | 12.674 |

- Betting lines are the last ones recorded by CollegeBasketballData. We cannot confirm they are true closing prices. Before 2022-23 none are from a named sportsbook.
- Rosters and Torvik ratings were downloaded after these seasons ended, so they could carry some hindsight. The version without Torvik is shown for that reason. Live results settle it.

When the model gave a team this chance, how often did it win?

| index | games | said | happened |
| ---: | ---: | ---: | ---: |
| 50% to 60% | 1471 | 0.55 | 0.569 |
| 60% to 70% | 1338 | 0.649 | 0.646 |
| 70% to 80% | 1170 | 0.748 | 0.763 |
| 80% to 90% | 879 | 0.849 | 0.867 |
| 90% to 100% | 906 | 0.953 | 0.968 |

## Final test: 2025-26 (opened once)
All choices were fixed before this season was opened on 2026-12-30. All games:

| method | games | log_loss | brier | picked_winner_% | margin_error | total_error |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Home team wins | 5752 | 0.6559 | 0.2316 | 61.72 | 11.6538 | 15.9037 |
| Elo | 5752 | 0.5513 | 0.1871 | 71.05 | 9.7817 | nan |
| My ratings only | 5752 | 0.5236 | 0.1781 | 71.96 | 9.1093 | 13.7188 |
| The model without Torvik | 5752 | 0.521 | 0.1769 | 72.18 | 9.0553 | 13.6382 |
| The model | 5752 | 0.5194 | 0.1759 | 72.72 | 9.0185 | 13.6049 |

Only games that also have a betting line:

| method | games | log_loss | brier | picked_winner_% | margin_error | total_error |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Home team wins | 5747 | 0.6557 | 0.2316 | 61.72 | 11.6553 | 15.9051 |
| Elo | 5747 | 0.5511 | 0.187 | 71.1 | 9.7822 | nan |
| My ratings only | 5747 | 0.5235 | 0.178 | 71.99 | 9.109 | 13.7161 |
| The model without Torvik | 5747 | 0.5208 | 0.1768 | 72.21 | 9.0552 | 13.6357 |
| The model | 5747 | 0.5192 | 0.1759 | 72.75 | 9.018 | 13.6022 |
| Closing line | 5747 | 0.52 | 0.1764 | 72.12 | 9.0134 | 13.3741 |

**Corrected on 2026-12-30.** The source lists some neutral-site spreads backwards this season, which made the line look worse than it was. Without neutral-site games:

| method | games | log_loss | brier | picked_winner_% | margin_error | total_error |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Home team wins | 5049 | 0.6506 | 0.229 | 64.49 | 11.7655 | 16.0188 |
| Elo | 5049 | 0.5416 | 0.183 | 72.13 | 9.7947 | nan |
| My ratings only | 5049 | 0.5154 | 0.1748 | 72.71 | 9.1047 | 13.7085 |
| The model without Torvik | 5049 | 0.5129 | 0.1737 | 72.77 | 9.0563 | 13.661 |
| The model | 5049 | 0.5107 | 0.1725 | 73.36 | 9.0083 | 13.6311 |
| Closing line | 5049 | 0.5051 | 0.1707 | 73.24 | 8.9195 | 13.4282 |

- Betting lines are the last ones recorded by CollegeBasketballData. We cannot confirm they are true closing prices. Before 2022-23 none are from a named sportsbook.
- Rosters and Torvik ratings were downloaded after these seasons ended, so they could carry some hindsight. The version without Torvik is shown for that reason. Live results settle it.

When the model gave a team this chance, how often did it win?

| chance | games | said | happened |
| ---: | ---: | ---: | ---: |
| 50% to 60% | 1453 | 0.55 | 0.544 |
| 60% to 70% | 1306 | 0.648 | 0.658 |
| 70% to 80% | 1179 | 0.748 | 0.74 |
| 80% to 90% | 878 | 0.847 | 0.862 |
| 90% to 100% | 936 | 0.957 | 0.964 |

By month:

| month | games | picked_winner | model_error | model_same_games | line_error |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2025-11 | 1245 | 79.92 | 9.74 | 9.73 | 9.75 |
| 2025-12 | 963 | 77.47 | 9 | 9.01 | 9.01 |
| 2026-01 | 1549 | 69.4 | 8.84 | 8.84 | 8.81 |
| 2026-02 | 1369 | 68.3 | 8.73 | 8.73 | 8.71 |
| 2026-03 | 613 | 69 | 8.67 | 8.67 | 8.72 |
| 2026-04 | 13 | 69.23 | 9.15 | 9.15 | 9.48 |

By favourite by:

| favourite by | games | picked_winner | model_error | model_same_games | line_error |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0-3 | 1522 | 54.34 | 8.97 | 8.97 | 8.95 |
| 3-7 | 1656 | 67.27 | 8.95 | 8.95 | 8.91 |
| 7-12 | 1290 | 79.77 | 8.52 | 8.52 | 8.62 |
| 12-20 | 797 | 92.1 | 9.32 | 9.32 | 9.28 |
| 20+ | 487 | 98.36 | 10.22 | 10.22 | 10.19 |

By conference (home team):

| conference | games | picked_winner | model_error | model_same_games | line_error |
| ---: | ---: | ---: | ---: | ---: | ---: |
| A-10 | 259 | 73.36 | 8.77 | 8.77 | 8.88 |
| ACC | 370 | 78.38 | 9.14 | 9.14 | 8.87 |
| ASUN | 161 | 67.08 | 8.85 | 8.85 | 8.95 |
| Am. East | 112 | 70.54 | 9.42 | 9.44 | 9.41 |
| American | 219 | 71.23 | 8.9 | 8.9 | 8.56 |
| Big 12 | 343 | 80.17 | 9.26 | 9.26 | 9.36 |
| Big East | 218 | 78.44 | 8.87 | 8.87 | 9.07 |
| Big Sky | 130 | 68.46 | 8.82 | 8.82 | 8.89 |
| Big South | 126 | 77.78 | 8.94 | 8.94 | 9.37 |
| Big Ten | 372 | 81.18 | 9.9 | 9.9 | 9.65 |
| Big West | 166 | 68.67 | 8.65 | 8.67 | 8.5 |
| CAA | 184 | 69.57 | 8.79 | 8.79 | 8.58 |
| CUSA | 182 | 63.19 | 8.7 | 8.7 | 8.64 |
| Horizon | 148 | 69.59 | 8.42 | 8.42 | 8.85 |
| Ivy | 98 | 65.31 | 9.63 | 9.63 | 9.35 |
| MAC | 190 | 72.63 | 8.89 | 8.89 | 8.97 |
| MEAC | 88 | 69.32 | 7.7 | 7.7 | 7.66 |
| MVC | 183 | 73.22 | 9.54 | 9.54 | 9.83 |
| Metro | 182 | 70.88 | 8.35 | 8.35 | 8.34 |
| Mountain West | 226 | 78.32 | 9.28 | 9.28 | 9.21 |
| NEC | 119 | 69.75 | 8.47 | 8.47 | 8.13 |
| OVC | 132 | 63.64 | 9.31 | 9.31 | 9.07 |
| Patriot | 147 | 68.71 | 8.76 | 8.72 | 8.53 |
| SEC | 333 | 79.58 | 9.67 | 9.67 | 9.94 |
| SWAC | 142 | 60.56 | 9.15 | 9.14 | 9.09 |
| SoCon | 137 | 69.34 | 8.62 | 8.62 | 9.16 |
| Southland | 155 | 70.32 | 8.61 | 8.61 | 8.68 |
| Summit | 119 | 69.75 | 9.29 | 9.29 | 9.33 |
| Sun Belt | 205 | 63.41 | 8.64 | 8.64 | 8.87 |
| UAC | 96 | 69.79 | 8.32 | 8.32 | 8.18 |
| WCC | 210 | 75.71 | 9.21 | 9.21 | 8.96 |

## What each feature group adds (2018-19 to 2023-24)
How much worse the forecasts get without each group. A z above about 2 is unlikely to be luck. Groups that did not help (`elo`, `matchups`) were dropped.

| group | margin_gain | margin_z | total_gain | total_z | log_loss_gain |
| ---: | ---: | ---: | ---: | ---: | ---: |
| elo | -0.0008 | -0.1195 | 0.0027 | 1.5071 | 0.0001 |
| torvik | 0.0333 | 3.8063 | 0.0025 | 1.1779 | 0.0014 |
| four_factors | 0.0098 | 3.3223 | 0.0146 | 4.9785 | 0.0003 |
| matchups | -0.0018 | -0.4951 | -0.0006 | 0.1945 | -0 |
| form | 0.0031 | 1.3624 | 0.0122 | 3.328 | 0.0002 |
| luck | 0.0132 | 4.9462 | 0.0005 | -0.1565 | 0.0008 |
| schedule | 0.004 | 3.3693 | 0.0007 | 0.0144 | 0.0002 |
| home_court | 0.0038 | 2.0572 | -0.0008 | 0.2499 | 0.0004 |
| absences | 0.0088 | 2.9196 | 0.0017 | 0.1567 | 0.0007 |
