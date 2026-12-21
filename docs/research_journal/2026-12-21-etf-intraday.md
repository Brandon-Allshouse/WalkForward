# 2026-12-21: the lean intraday ranker on liquid ETFs at measured costs

**Starting point.** ridge_15m_lean (families A, H, I) has a real 15-minute ranking signal on stocks
(IC +0.0192, t 15.5) but keeps almost none of it at the dataset's assumed 8 bps round trip (Sharpe
0.10 on 20 trades); `wf costs breakeven` gives 0.72 / 0.57 at 2 / 4 bps (journal
2026-12-17-cost-edge). Stock quotes from IEX are unreliable (META 14 bps is a thin-book artifact), but
the collector's quoted spreads on the core ETFs are tight and consistent, and the ETFs are also where
the paper ORB probe has real marketable fills. So: is there an intraday edge on the ETFs alone, priced
at what ETF execution has actually been measured to cost?

## Pre-registration (written before any real-data run of this study)

**Universe.** The 15 core ETFs of `configs/system.yaml` (SPY, QQQ, IWM, DIA, XLE, XLF, XLK, XLV, XLY,
XLP, XLI, XLU, XLB, TLT, GLD). All 15 have cached IEX minute bars from 2020-07 to 2026-12 and SIP daily
bars (checked in the cache listing, no run). No stocks.

**Cost (pre-registered: 4.0 bps round trip, 2.0 bps a side).** Measured inputs, read before any run:
- Quoted half-spreads, collector (`data/costs/spreads/`, sessions 2026-12-16..18, 15 ETFs x 13
  half-hour buckets x 3 sessions = 585 rows): median of the bucket means 0.62 bps, p90 1.17 bps;
  p90 of the within-bucket p90 2.34 bps (GLD's first bucket reaches 22 bps, the rest are tight).
- Marketable fills, `reports/costs/2026-12-18.md` (orb_probe, 61 limit-marketable ETF fills, paper):
  slippage against the decision price mean +1.42 bps, median +1.94, p90 +6.02 a side. This already
  includes crossing the spread.
- Derivation: the larger of 2 x the p90 quoted half-spread (2.34 bps round trip) and 2 x the median
  measured fill slippage (3.88 bps), rounded **up** to 4.0 bps. It is above the measured median
  quoted round trip (1.24 bps) and above the measured median fill round trip (3.88 bps). The 2x stress
  is 8 bps, the stock dataset's old assumption.

**Model (no tuning beyond the existing configs).** New code only for the cost: an optional
`label_round_trip_bps` in the feature-set config (labels and the trade simulation use it instead of
the system cost; unset sets and their hashes are unchanged). New configs:
- `configs/features/intraday_etf.yaml`: intraday_v1's dataset (feed, start, grid) with
  `symbols: core`, `label_round_trip_bps: 4.0`, and only the families the lean models use (A, H, I: the
  same 24 features ridge_15m_lean keeps after dropping B-F and M; cheaper to build, same model inputs).
- `configs/models/ridge_15m_lean_etf.yaml`: ridge_15m_lean unchanged except the feature set (families
  A, H, I; alpha tuned in-window over 10/100/1000; 12-month train / 3-month test; trade when the
  predicted gross edge is above 2 x cost; up to 10 positions of 10%; long only). **Primary.**
- `configs/models/ridge_30m_lean_etf.yaml`: ridge_30m_lean on the same store (the build now writes the
  30-minute label itself). **Secondary**, same rule.
- Comparison at the old cost: `configs/features/intraday_etf_8bps.yaml` (same, system cost 8 bps) and
  `ridge_15m_lean_etf_8bps.yaml`. Reported, not part of the verdict.

**Cross-sectional or time series?** The pipeline's ridge is pooled: it predicts each row's absolute net
return and trades a row when the prediction clears 2 x cost (largest edges first when more than 10
qualify). It is therefore already a time-series rule with a cross-sectional ordering, and that does not
need a large cross-section. 15 ETFs are enough for the per-timestamp rank IC (noisier than on ~100
stocks, but unbiased). Family H (relative to the market, a cross-sectional transform) is computed over
the 15 ETFs. Decision: keep the pipeline as it is; no new ranking code.

**Falsification (each model).** Falsified if any of: out-of-sample IC not positive with t >= 2; walk-
forward Sharpe at 2x the pre-registered cost (8 bps) not positive; Sharpe at 1x (4 bps) below SPY buy and
hold over the same out-of-sample sessions. Also reported: Sharpe at 1.5x, trades, average net per trade,
max drawdown, deflated Sharpe, the 8 bps comparison run, and the `wf costs breakeven` curve (1, 2, 3, 4,
6, 8 bps; a diagnostic, not a trial).

**Caveats stated up front.** A quoted spread is not the full execution cost (market impact, adverse
selection, latency); the fill slippage comes from paper fills, which Alpaca simulates; three sessions of
quotes and 61 fills are a thin base. The cost assumption is flat per trade, not per symbol or time of
day.

## Results

**Runs.** Builds (not trials): `intraday_etf` (0c715da0a566) and `intraday_etf_8bps` (1d2a564c1817),
553,215 rows each, 15 symbols, 2020-07-27 to the research cutoff, ~50 s each. Then 3 `wf train` runs, 20 walk-
forward windows each (12-month train / 3-month test), out of sample 2021-07-27..2026-06-18, 1,230
sessions; SPY Sharpe 0.80 over the same sessions. Costs are multiples of each set's own label cost.

| model | run id | cost (1x) | IC (t) | trades | avg net | Sharpe 1x | 1.5x | 2x | return 1x | max DD | deflated |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **ridge_15m_lean_etf** (primary) | 20261221-033931-f11264b7 | 4 bps | +0.0209 (9.9) | 9 | -60.5 bps | -0.34 | -0.35 | -0.35 | -0.5% | -0.7% | 0.00 |
| ridge_30m_lean_etf (secondary) | 20261221-034129-5a43ba3b | 4 bps | +0.0125 (4.8) | 216 | -7.3 bps | -0.48 | -0.59 | -0.70 | -1.6% | -2.6% | 0.00 |
| ridge_15m_lean_etf_8bps (comparison) | 20261221-034323-6a9ca654 | 8 bps | +0.0209 (9.9) | 0 | n/a | 0.00 | 0.00 | 0.00 | 0.0% | 0.0% | 0.00 |

(Model versions are `<name>-<run id>` in `experiments/models/`.) The 8 bps run fits the same model
(a cost shift moves only the ridge intercept): its predictions are exactly 4 bps lower on every row, so
its IC is identical; at a 16 bps bar no ETF prediction ever qualifies.

**Cost curves (diagnostic, `wf costs breakeven`, not trials).** Sharpe (trades, average net bps a trade):

| round trip | 15m ETF | 30m ETF |
|---|---|---|
| 0.5 bps | 0.30 (37,382, +0.2) | 0.39 (45,972, +0.3) |
| 1 bps | 0.13 (9,322, +0.2) | -0.19 (19,104, -0.2) |
| 1.5 bps | 0.15 (2,665, +0.5) | 0.14 (8,522, +0.3) |
| 2 bps | 0.06 (849, +0.4) | 0.08 (4,123, +0.3) |
| 3 bps | -0.32 (93, -8.7) | -0.37 (932, -2.5) |
| 4 bps | -0.34 (9, -60.5) | -0.48 (216, -7.3) |
| 6 bps | 0.00 (0) | 0.28 (14, +15.2) |
| 8 bps | 0.00 (0) | 0.45 (1, +35.1) |

**Why (diagnostic).** The ranking is real on ETFs (IC +0.021, t 9.9, slightly above the stock model's
+0.019), but ETF moves are small and the predictions smaller: the 15-minute gross label has a standard
deviation of 17.9 bps, the predicted gross 0.94 bps (99th percentile 2.8 bps). Realized gross return by
prediction decile, 15 minutes: -0.45, -0.14, -0.02, -0.02, -0.04, +0.01, +0.14, +0.20, +0.10, **+0.87**
bps; 30 minutes: -0.10 ... **+0.99** bps. Even the top decile earns under 1 bp before costs, below the
measured median quoted round trip (1.24 bps) and far below the measured fill cost (~3.9 bps). The few rows
whose prediction clears a 4 bps x 2 bar are the overconfident tail (9 trades, 22% hit rate, -60 bps each),
the same tail breakdown the stock model shows (journal 2026-12-17-cost-edge).

## Verdict

**Falsified** for both models by every leg of the pre-registered rule except the IC: the IC is positive
and significant (t 9.9 / 4.8), but the walk-forward Sharpe at 2x the pre-registered cost is negative
(-0.35 / -0.70) and the Sharpe at 1x (-0.34 / -0.48) is far below SPY's 0.80. The cost curve is positive
only at 2 bps round trip or less, and even there it earns +0.2-0.5 bps a trade (Sharpe <= 0.4): the
signal is statistically real and economically empty on ETFs. Cheap ETF execution does not rescue the lean
ranker, because ETFs are cheap to trade for the same reason they are hard to predict: they are diversified
and move little in 15-30 minutes. Registry trial count after this and the same-day overlay study:
15,095 rows in `trials` (14,695 before; the three trainings added 60, the overlay's two walk-forwards 340).

**Caveats.** Quoted spread is not the full execution cost; the fill slippage is from simulated paper fills;
3 sessions of quotes, 61 fills; flat cost per trade. None of them matters for the verdict: the model's
best decile earns less than the cheapest measured round trip.

## Decisions

- No candidate, no shadow. Keep `label_round_trip_bps` (small, tested, default off: existing sets' hashes
  and stores unchanged) for any future universe whose measured costs differ from the default.
- The ETFs are better used as inputs to the stock ranker (they already are, via families H and I) than as
  its universe. An intraday ETF strategy would need a predictable move several times larger than 15-30
  minutes' noise: e.g. event windows (the open, macro releases), not the regular 15-minute grid.
