# Rank signal for playing (rank_play.py)

Lower log loss and Brier are better; AUC is how well it orders who plays.

| use          | model                           | fit_on   | tested_on   |   n_test |   log_loss |   brier |   auc |
|:-------------|:--------------------------------|:---------|:------------|---------:|-----------:|--------:|------:|
| pending      | before (flat after-a-miss rate) | <= 2025  | > 2025      |      102 |      0.691 |   0.249 | 0.5   |
| pending      | with the rank                   | <= 2025  | > 2025      |      102 |      0.614 |   0.21  | 0.739 |
| questionable | before (injury model)           | <= 2024  | > 2024      |      165 |      0.489 |   0.159 | 0.766 |
| questionable | with the rank                   | <= 2024  | > 2024      |      165 |      0.474 |   0.152 | 0.786 |

| use          | term   |    coef |   n | seasons   | fit_date   |
|:-------------|:-------|--------:|----:|:----------|:-----------|
| pending      | const  |  0.9178 | 222 | 2025-2026 | 2026-12-15 |
| pending      | lr     | -0.9785 | 222 | 2025-2026 | 2026-12-15 |
| pending      | unr    |  0.8031 | 222 | 2025-2026 | 2026-12-15 |
| questionable | const  |  0.2768 | 999 | 2021-2025 | 2026-12-15 |
| questionable | lm     |  1.0347 | 999 | 2021-2025 | 2026-12-15 |
| questionable | lr     | -0.3203 | 999 | 2021-2025 | 2026-12-15 |
| questionable | unr    |  0.7135 | 999 | 2021-2025 | 2026-12-15 |
