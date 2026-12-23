# 2026-12-22: a weekly mix of stocks, Treasuries, property and gold as a low-risk core

**Question.** Does an unlevered, long-only mix of liquid funds from different asset classes, reset once a week, beat SPY per unit of risk after costs?

**Reason.** Most ideas here died of costs. A weekly mix trades little against what it holds, so costs can't decide it. Nothing like it was tested: volatility and trend were only applied to the US market alone
(2026-12-22-weekly-market-timing), and the cross-asset trend in 2026-12-22-frequent-etf-rules picked the five best of 53 funds.

## Pre-registration (written 2026-12-22 18:45:50 ET, before any return of these mixes was computed; only coverage was counted)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 67 seconds after it, and the entry had not been committed when it ran. That no return was seen before the rules were fixed rests on our word.

**Known when written: a lot.** We know roughly how these assets did: gold rose strongly over the sample, bonds gained until 2020 and fell hard in 2022, foreign stocks trailed the US, and SPY had an unusually good run since 2009.
Choosing the funds today can't be blind, so a pass on 2005-2026 is not proof. Published:
- Weights by inverse volatility, not levered: Sharpe 0.52 against 0.35 for US stocks (stocks and bonds, 1926-2010), and 0.62 against 0.38 for global stocks (with credit and commodities, 1973-2010), before costs
  (Asness, Frazzini, Pedersen 2012, table 2; the authors sell such funds). Anderson, Bianchi and Goldberg (2012) also find the highest Sharpe for the unlevered version, but results that change with the period and are rarely significant.
- Trend on five asset classes, a fifth each, cash below the 10-month average (Faber 2007): stock-like returns with bond-like risk, 1972-2005. That is where the rule was found.

**Funds,** one a class: SPY, EFA (foreign stocks), VNQ (property), IEF (7-10 year Treasuries), GLD. This is Faber's list with gold in place of commodities, because no broad commodity fund is stored here.
*That swap is a choice with hindsight:* gold did far better than commodities. Credit is left out: it is mostly Treasuries plus stocks.

**Rules, one version each, no other values tried:**
1. *Equal:* a fifth in each fund.
2. *Inverse volatility:* weights in proportion to 1 / volatility, adding up to 1. Volatility from exponentially weighted squared daily returns, half-life 20 sessions, as in 2026-12-22-weekly-market-timing (Asness et al. use three years of monthly returns, which would cost two years of data).
3. *Trend:* a fifth in each fund whose total-return index is above its 200-session average (Faber's 10 months), else that fifth in T-bills. Decided weekly, not monthly.
4. ***AGGRESSIVE:** trend with 3x funds.* Rule 3, but SPY's fifth is held in UPRO (3x S&P 500) and the Treasuries' fifth in TMF (3x 20-year Treasuries), switched by SPY's and TLT's own averages. Real fund prices, so fees and decay are in.
   It asks whether leveraged funds can bring the mix up to SPY's risk without spoiling it. Invested up to 1.8 times the account.

**Timing and costs.** Decide at a week's last close, trade at the next session's close, earn from the session after. Between trades the holdings drift. Uninvested money earns the T-bill rate (French's file).
Costs 4 bps of the traded amount a side, 8 for UPRO and TMF; 2x doubles both. They are assumed, the 4 as in the weekly timing study, not measured for these funds.

**Data (counted).** All five funds from 2004-11-19 to 2026-06-18, no missing or double session; no session lacks a T-bill rate. SPY, TLT and GLD agree with consolidated closes on all 2,630 sessions since 2016; the other funds are not in the bar cache, so they are unchecked.

| Sample | Rules | Earning | Years |
|---|---|---|---|
| **Main** | 1 to 3 | 2005-09-13 to 2026-06-18 | 20.7 |
| | 4 | 2009-06-30 to 2026-06-18 | 16.9 |
| **Older** (US stocks from French and a 10-year Treasury modelled from its yield, as in 2026-12-22-month-end-rebalancing) | 1 to 3, on two assets | 1962-11-20 to 2004-11-18 | 42.0 |

**All Sharpe ratios are in excess of T-bills.** Otherwise a calm mix would get credit for interest. Holding SPY and T-bills in any fixed proportion leaves this Sharpe unchanged, so the Sharpe difference to SPY is also the difference to a *plain mix of SPY and cash of equal risk*:
lower risk alone can't pass. The drawdown is compared with that equal-risk mix directly.

**Beats SPY (rules 1 to 4), all needed:**
- Sharpe above SPY's with a paired t >= 2.5 at 1x (two-sided 5% shared by four rules), and above it at 2x;
- above it in both halves (up to 2015, since 2016);
- a smaller maximum drawdown than the equal-risk mix of SPY and cash;
- rules 1 to 3: Sharpe above the stock market's in the older sample too; rule 4: at least rule 3's Sharpe over the same sessions.

**Lead:** everything except the t. **Otherwise falsified.** A lead is no winner; it only earns a forward shadow.

**How much rests on the bond bull market, and on gold.** Two reports go next to every verdict:
- *Without one asset's gain:* the same daily path, but bonds, then gold, had earned only the T-bill rate on average. If either brings the Sharpe below SPY's, the result is called "rests on bonds" or "rests on gold", whatever the verdict.
- *Years in which the 10-year yield ended higher than the year before,* against the others, for both samples. The older one includes the rise from 1962 to 1981. Drawdowns inside these groups join separate years and mean little.

**Also reported:** yearly return, volatility, drawdown and worst day of each rule and of SPY; and, as information only, the return at SPY's volatility with free borrowing at the T-bill rate, which this account can't get.

**What it can detect: too little.** The t of the Sharpe difference depends on the length and on the correlation with SPY, which was assumed, not looked up:

| Correlation with SPY | 20.7 years: reaches t 2.5 / found four times in five | 42 years |
|---|---|---|
| 0.5 | 0.55 / 0.73 | 0.39 / 0.52 |
| 0.7 | 0.43 / 0.57 | 0.30 / 0.40 |
| 0.9 | 0.25 / 0.33 | 0.17 / 0.23 |

The published differences are about 0.17 to 0.24 before costs. **So a real edge of the published size would most likely miss the bar.** Finding 0.2 at a correlation of 0.7 four times in five takes about 167 years. The study can reject a rule or name a lead; it can hardly prove one, and a failed t is not evidence against diversification.

**What could settle it (not needed here):**
- *Many countries over a century:* the Jordà-Schularick-Taylor macrohistory database, yearly total returns of stocks, government bonds and bills in 16 countries since 1870, a free download for non-commercial use. If its overlapping countries are worth about 500 independent years, it detects about 0.12.
  Yearly data fits rules 1 and 2 with slower settings, not the weekly trend, and has no gold. This is the best next step.
  *Added later the same day: counted and stopped.* The data are worth about 160 to 230 independent years, not 500, and would detect a gain of 0.05 to 0.14 depending on the mix. But no decision of this project hangs on the answer, so it is not the best next step (see `docs/ideas_backlog.md`).
- *Other countries, daily:* yields and stock indexes for Germany, Japan, Canada and Australia are here, but some of the indexes leave out dividends and there are no local T-bill rates, which would favour the mix. Not used.
- *Gold before 2004:* a daily London price series from 1968 would need a download; the price was only free from the early 1970s.
- *A forward shadow:* honest, but far too slow to prove anything.

**Weaknesses**
- The funds, and gold above all, were chosen knowing the outcome.
- The older sample has two of the five assets, its bond is a model without fees, and its stock index could not be bought for most of the time. It is new to this project in this form, not to the literature.
- Two or three crashes decide the drawdowns.
- SPY itself had an exceptional period; the test can't tell a poor mix from a lucky benchmark.
- Taxes are ignored. Weekly resets create short-term gains.
- Property and foreign stocks move much like SPY, so equal weights are about 60% stock risk or more.

**For paper trading the owner would have to allow:** positions that are re-decided weekly but often held for months, against the limit of 5 sessions (research: 7). The weekly timing study was judged the same way, in research only; the one exception on paper so far is the municipal trade.
Rule 4 would also need permission for leveraged funds outside research. At $1,000 a fifth is $200, so fractional shares are needed, and idle cash earns T-bill interest only if it sits in a T-bill fund.

**Trials logged:** seven (four rules, three of them also on the older sample).

**Expected.** *Beats SPY:* about 2% for any rule. *Lead:* about one in four for at least one, most likely rule 2 or 3; the half since 2016, with SPY's strong run and the bond losses of 2022, is the likeliest place to fail. The drawdowns should be clearly smaller than SPY's, and the yearly returns lower.
I expect any lead to rest on gold or bonds.

**Run, from the main checkout:** `uv run --no-sync python docs/research_journal/scripts/2026-12-22-diversified-core.py study`

Sources: [Asness, Frazzini, Pedersen 2012](https://www.aqr.com/-/media/AQR/Documents/Insights/Journal-Article/Leverage-Aversion-and-Risk-Parity.pdf), [Anderson, Bianchi, Goldberg 2012](https://ideas.repec.org/a/taf/ufajxx/v68y2012i6p75-93.html) (abstract only),
Faber 2007 (SSRN 962461; summaries only), [macrohistory database](https://www.macrohistory.net/database/).

## Results (run once, 2026-12-22 18:46 ET): all four rules falsified, no lead

Run `20261222-234657-3b38b2b1`, seven trials; the registry counts 27,325. Sharpe ratios are in excess of T-bills, at 1x costs. The run was started from a worktree with copies of the inputs and logged in the main registry.

| Rule | Sharpe / 2x | SPY | Paired t | To 2015: rule / SPY | Since 2016: rule / SPY | Older sample: rule / market |
|---|---|---|---|---|---|---|
| 1 equal | 0.55 / 0.55 | 0.55 | -0.01 | 0.48 / 0.38 | 0.67 / 0.75 | 0.46 / 0.41 |
| 2 inverse volatility | 0.67 / 0.66 | 0.55 | 0.80 | 0.71 / 0.38 | 0.63 / 0.75 | 0.44 / 0.41 |
| 3 trend | 0.58 / 0.56 | 0.55 | 0.12 | 0.53 / 0.38 | 0.65 / 0.75 | 0.49 / 0.41 |
| 4 trend, 3x funds (aggressive) | 0.73 / 0.71 | 0.83 | -0.38 | 0.86 / 0.97 | 0.65 / 0.75 | none |

| Rule | Return a year: rule / SPY / SPY and cash at equal risk | Worst fall: the same three | Worst day: rule / SPY |
|---|---|---|---|
| 1 equal | 8.6% / 11.1% / 8.6% | -38% / -55% / -41% | -8.3% / -11.0% |
| 2 inverse volatility | 7.3% / 11.1% / 6.3% | -22% / -55% / -27% | -4.8% / -11.0% |
| 3 trend | 6.1% / 11.1% / 5.9% | -13% / -55% / -24% | -3.3% / -11.0% |
| 4 trend, 3x funds (aggressive) | 10.2% / 15.1% / 11.5% | -20% / -34% / -25% | -4.2% / -11.0% |

- **Every rule has a lower Sharpe than SPY since 2016,** so none is even a lead. No paired t is above 0.80 (needed 2.5).
- **Equal weights are SPY and cash by another name:** same Sharpe, same return at equal risk.
- **Rule 2 rests on gold:** without gold's gain its Sharpe is 0.46, below SPY's 0.55; without the bonds' gain 0.58. **Rule 3 rests on gold too:** 0.39 without it, and 0.550 without bonds, just below SPY's 0.553. Rule 1, level with SPY anyway, has 0.40 and 0.53. Rule 4, already below SPY's 0.83, has 0.63 without gold and 0.64 without TMF.
- **Rates decide it.** In years with rising yields every rule lost to SPY: rule 2 0.32 against 0.68, and in the older sample -0.29 against 0.33. In the other years it won clearly.
- **What is left is a smaller fall:** the trend mix fell 13% at worst, against 24% for SPY and cash of equal risk. It is one number from two or three crashes, and it cost five points of return a year against SPY.

**Decision:** falsified; no shadow and no paper trade. As written beforehand, the test is too weak to prove that diversification doesn't help: a real gain of the published size would probably have been missed. It doesn't give this project a winner.
