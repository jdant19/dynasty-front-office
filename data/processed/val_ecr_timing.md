# FantasyPros rank timing back-test

Player-weeks: Sunday games, 2025-2026, ranked in all three versions, within 1.5x starters' range. News = position rank moved 12+ places from Wednesday to Sunday morning.

| subset   | version   |   player_weeks |   weeks |   spearman |   fp_proj_mae |   fp_proj_rows |
|:---------|:----------|---------------:|--------:|-----------:|--------------:|---------------:|
| all      | early     |           8112 |      30 |      0.46  |          4.6  |           8112 |
| all      | sat       |           8112 |      30 |      0.481 |          4.5  |           8112 |
| all      | sun       |           8112 |      30 |      0.486 |          4.47 |           8112 |
| news     | early     |            283 |      30 |      0.085 |          4.92 |            283 |
| news     | sat       |            283 |      30 |      0.244 |          4.22 |            283 |
| news     | sun       |            283 |      30 |      0.302 |          3.92 |            283 |
| no news  | early     |           7829 |      30 |      0.47  |          4.59 |           7829 |
| no news  | sat       |           7829 |      30 |      0.484 |          4.51 |           7829 |
| no news  | sun       |           7829 |      30 |      0.486 |          4.49 |           7829 |

Model blend (2025 back-test) vs Sunday-morning FantasyPros projection:

| subset         |   player_weeks |   model_mae |   fp_sun_mae |   model_bias |   best_weight_on_fp_sun |   mixed_mae |
|:---------------|---------------:|------------:|-------------:|-------------:|------------------------:|------------:|
| news           |            158 |        3.95 |         3.88 |         1.52 |                    1    |        3.88 |
| no news        |           4412 |        4.13 |         4.48 |         0.61 |                    0.4  |        4.19 |
| moved up 12+   |            136 |        4.08 |         4.03 |         2.17 |                    1    |        4.03 |
| moved down 12+ |             22 |        3.12 |         2.99 |        -2.48 |                    0.53 |        2.99 |

Version times (Central): early 2025-09-03 to 2026-12-02; sat 2025-09-06 to 2026-12-05; sun 2025-09-07 to 2026-12-06
