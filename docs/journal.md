# Research journal

Dated entries: ablations, experiments, decisions.

- 2026-12-16 09:26 UTC: ablation (ridge_15m.yaml): family A (price_action): DROP; Sharpe at 1.5x costs -0.23 with vs 0.61 without; IC +0.0153 vs +0.0091 [ridge_15m-20261216-092230-7eeb745e / ridge_15m-noa-20261216-092656-42370a7d]

- 2026-12-16 09:38 UTC: ablation (ridge_15m.yaml): family B (trend): KEEP; Sharpe at 1.5x costs -0.23 with vs -0.76 without; IC +0.0153 vs +0.0166 [ridge_15m-20261216-093254-7eeb745e / ridge_15m-nob-20261216-093806-10b4bfbb]

- 2026-12-16 09:49 UTC: ablation (ridge_15m.yaml): family C (momentum): KEEP; Sharpe at 1.5x costs -0.23 with vs -0.46 without; IC +0.0153 vs +0.0157 [ridge_15m-20261216-094402-7eeb745e / ridge_15m-noc-20261216-094927-59ad0ad9]

- 2026-12-16 10:00 UTC: ablation (ridge_15m.yaml): family D (mean_reversion): KEEP; Sharpe at 1.5x costs -0.23 with vs -0.39 without; IC +0.0153 vs +0.0158 [ridge_15m-20261216-095524-7eeb745e / ridge_15m-nod-20261216-100050-7cd1981f]

- 2026-12-16 10:11 UTC: ablation (ridge_15m.yaml): family E (volatility): DROP; Sharpe at 1.5x costs -0.23 with vs 0.01 without; IC +0.0153 vs +0.0159 [ridge_15m-20261216-100647-7eeb745e / ridge_15m-noe-20261216-101158-6b0ffb43]

- 2026-12-16 10:23 UTC: ablation (ridge_15m.yaml): family F (volume_flow): DROP; Sharpe at 1.5x costs -0.23 with vs -0.16 without; IC +0.0153 vs +0.0158 [ridge_15m-20261216-101753-7eeb745e / ridge_15m-nof-20261216-102307-0c2c31d8]

- 2026-12-16 10:33 UTC: ablation (ridge_15m.yaml): family H (relative): DROP; Sharpe at 1.5x costs -0.23 with vs 0.22 without; IC +0.0153 vs +0.0093 [ridge_15m-20261216-102904-7eeb745e / ridge_15m-noh-20261216-103353-3cfcdae1]

- 2026-12-16 10:45 UTC: ablation (ridge_15m.yaml): family I (regime): DROP; Sharpe at 1.5x costs -0.23 with vs -0.09 without; IC +0.0153 vs +0.0148 [ridge_15m-20261216-103949-7eeb745e / ridge_15m-noi-20261216-104514-6083272e]

- 2026-12-16 10:56 UTC: ablation (ridge_15m.yaml): family M (calendar): DROP; Sharpe at 1.5x costs -0.23 with vs -0.12 without; IC +0.0153 vs +0.0154 [ridge_15m-20261216-105111-7eeb745e / ridge_15m-nom-20261216-105639-cf7a44d8]

- 2026-12-16 10:58 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family A (price_action): KEEP by paired IC (trades 77/3, Sharpe needs 100); IC gain +0.0063 (t +7.8); Sharpe at 1.5x -0.23 with vs 0.61 without; IC +0.0153 vs +0.0091 [ridge_15m-20261216-092230-7eeb745e / ridge_15m-noa-20261216-092656-42370a7d]

- 2026-12-16 10:58 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family B (trend): DROP by paired IC (trades 77/81, Sharpe needs 100); IC gain -0.0012 (t -3.7); Sharpe at 1.5x -0.23 with vs -0.76 without; IC +0.0153 vs +0.0166 [ridge_15m-20261216-093254-7eeb745e / ridge_15m-nob-20261216-093806-10b4bfbb]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family C (momentum): DROP by paired IC (trades 77/53, Sharpe needs 100); IC gain -0.0004 (t -1.3); Sharpe at 1.5x -0.23 with vs -0.46 without; IC +0.0153 vs +0.0157 [ridge_15m-20261216-094402-7eeb745e / ridge_15m-noc-20261216-094927-59ad0ad9]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family D (mean_reversion): DROP by paired IC (trades 77/66, Sharpe needs 100); IC gain -0.0005 (t -2.0); Sharpe at 1.5x -0.23 with vs -0.39 without; IC +0.0153 vs +0.0158 [ridge_15m-20261216-095524-7eeb745e / ridge_15m-nod-20261216-100050-7cd1981f]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family E (volatility): DROP by paired IC (trades 77/61, Sharpe needs 100); IC gain -0.0005 (t -1.7); Sharpe at 1.5x -0.23 with vs 0.01 without; IC +0.0153 vs +0.0159 [ridge_15m-20261216-100647-7eeb745e / ridge_15m-noe-20261216-101158-6b0ffb43]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family F (volume_flow): DROP by paired IC (trades 77/78, Sharpe needs 100); IC gain -0.0005 (t -2.9); Sharpe at 1.5x -0.23 with vs -0.16 without; IC +0.0153 vs +0.0158 [ridge_15m-20261216-101753-7eeb745e / ridge_15m-nof-20261216-102307-0c2c31d8]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family H (relative): KEEP by paired IC (trades 77/52, Sharpe needs 100); IC gain +0.0060 (t +10.9); Sharpe at 1.5x -0.23 with vs 0.22 without; IC +0.0153 vs +0.0093 [ridge_15m-20261216-102904-7eeb745e / ridge_15m-noh-20261216-103353-3cfcdae1]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family I (regime): KEEP by paired IC (trades 77/54, Sharpe needs 100); IC gain +0.0005 (t +2.3); Sharpe at 1.5x -0.23 with vs -0.09 without; IC +0.0153 vs +0.0148 [ridge_15m-20261216-103949-7eeb745e / ridge_15m-noi-20261216-104514-6083272e]

- 2026-12-16 10:59 UTC: ablation re-judged (ridge_15m.yaml, paired-IC rule): family M (calendar): DROP by paired IC (trades 77/67, Sharpe needs 100); IC gain -0.0000 (t -0.6); Sharpe at 1.5x -0.23 with vs -0.12 without; IC +0.0153 vs +0.0154 [ridge_15m-20261216-105111-7eeb745e / ridge_15m-nom-20261216-105639-cf7a44d8]
