# Player stat lines

Generated 2026-12-30 22:33 UTC. **Backtests, not live results.** Average miss per player and game; lower is better.

Players who took the court, had played at least 3 games and averaged at least 10 minutes. This measures the stat line of someone who plays, not whether they will play.

## Validation: 2024-25

86,996 player games.

| stat | the model | season average | last 5 games | inside range % |
| ---: | ---: | ---: | ---: | ---: |
| Minutes | 4.956 | 5.404 | 5.105 | 82.9 |
| Points | 4.154 | 4.243 | 4.335 | 81.4 |
| Rebounds | 1.772 | 1.833 | 1.874 | 84.2 |
| Assists | 1.046 | 1.076 | 1.106 | 87.1 |
| Threes made | 0.737 | 0.746 | 0.767 | 88 |

## Final test: 2025-26 (opened once, 2026-12-30)

87,539 player games.

| stat | the model | season average | last 5 games | inside range % | inside corrected range % |
| ---: | ---: | ---: | ---: | ---: | ---: |
| Minutes | 4.965 | 5.423 | 5.112 | 82.8 | 82.8 |
| Points | 4.214 | 4.287 | 4.381 | 84.6 | 81.9 |
| Rebounds | 1.775 | 1.826 | 1.874 | 84.7 | 84.5 |
| Assists | 1.065 | 1.091 | 1.12 | 87.8 | 87.5 |
| Threes made | 0.744 | 0.748 | 0.771 | 88.8 | 88.3 |

After the test was opened, ranges were found to be too wide for high scorers. The correction was chosen on 2022-23 to 2024-25. Misses did not change.

Ranges are meant to hold 80% of results. Rebounds, assists and threes are small whole numbers, so their ranges cannot land on exactly 80%.

A projected-lineup value built from this model was also tried in the score model. It did not improve 2018-19 to 2024-25, so scores do not use it.

## Do players and injuries make the spread better?

Studied once, by hand, on 2019-20 to 2024-25 (not recomputed by this command).

- Regulars who missed the last game are already part of the score model. That lowers the average miss from 8.876 to 8.868 points: real, but small.
- When someone averaging 24+ minutes sits unexpectedly, their team finishes about 1.4 points worse than predicted. That happens in about 1 game in 8. Correcting for it cut the miss in those games by 0.05 to 0.10 points. This looks at who really played, so it is the most that perfect news could add, not a model result.
- Points lost to players already missing were tried as an extra input. No gain on 2018-19 to 2023-24, so not used.
