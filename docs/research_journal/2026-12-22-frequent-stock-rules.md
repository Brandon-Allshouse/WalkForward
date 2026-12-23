# 2026-12-22: five stock rules that trade often

**Question.** Do stocks where somebody reacts late, or has to trade at a known time, pay more than their costs when they are traded several times a week?

**Run 2026-12-22, all five falsified;** results at the end. The counts below come from an earlier run in which every price after a purchase was blanked.

## Pre-registration (written 2026-12-22 17:33 ET)

**The rules, one version each, no sweep:**

| | Buy | When | Sold | Trades a year |
|---|---|---|---|---|
| **1. Quiet fall** | mid and small caps that fell at least 3 of their own standard deviations and 3%, net of their band, **without any 8-K** from the session before to the purchase | the next close | 5 sessions later | about 240 |
| **2. Filing rise** | mid and small caps that rose at least 2 standard deviations and 2% on the day of an 8-K that isn't about results | the next close | 5 sessions later | about 160 |
| **3. Lagging small caps** | small caps that gained less than half as much as the larger companies of their industry, on a day when those beat the market by 2% or more | the next close | 5 sessions later | about 280 (125 to 400) |
| **4. Filing by noon** | up to five of the 100 largest with an 8-K since yesterday's close that isn't about results, up at least half a standard deviation net of the others at 12:55 | 13:00 | same day's close | about 135 |
| **5. Leveraged-fund close (AGGRESSIVE)** | the one stock of the 100 largest with the biggest gain, at least 3% by 15:25, among those with a **leveraged fund on that single stock**. The whole $1,000 | 15:30 | same day's close | about 165 |

**Why each could work**
- **1 and 2.** After extreme days, prices came back by about 80 bps when no news was found, and kept going when it was
  ([Boudoukh and others](https://www.nber.org/papers/w18725)). Moves with information drift, others reverse ([Savor 2012](https://econpapers.repec.org/RePEc:eee:jfinec:v:106:y:2012:i:3:p:635-659)); the same over one week in 2000-2012
  ([news momentum](https://www1.villanova.edu/dam/villanova/VSB/assets/marc/marc2018/SSRN-id2667658.pdf)). Whoever sells without news pays for a quick sale; news is absorbed slowly. **Against it:** one study finds that falls without announcements
  *continue* (Lu, Wang and Wang), and the rise after "other events" filings partly reverses ([Tao](https://haslam.utk.edu/wp-content/uploads/2024/04/Tao-8K_Manipulation_04_22_2024.pdf)).
- **3.** News about an industry reaches its small companies late ([Hou 2007](https://ideas.repec.org/a/oup/rfinst/v20y2007i4p1113-1138.html)), most of all those that few analysts follow. We found no test on recent years.
- **4.** Filings with the largest run-up before the official time stamp also rose most afterwards ([conference paper, 2020](http://www.aeaweb.org/conference/2020/preliminary/paper/ysbrKYQS), 30-minute windows). Bought at 13:00 because the spread is then about half of that after the open.
- **5.** A fund that promises twice the day's return must buy after a rise, near the close, whatever the price. In broad indexes this moved prices in the last hour ([Federal Reserve, 2013](https://www.federalreserve.gov/pubs/feds/2013/201348/index.html));
  in Korea traders now bet on it in single stocks ([2026 preprint](https://arxiv.org/abs/2608.03703)). We found no test on US single stocks.

All sources were read as summaries or search extracts, not in full. None gives a number for our exact rule.

**Why these aren't earlier rules in disguise**
- Reversal in mid and small caps (`2026-12-21-small-cap-reversal`) ranked every stock by its last days. Rule 1 trades only single extreme days, and the filing decides: information no earlier reversal used.
- Buyback announcements (waiting) are one kind of filing that rule 2 also holds, so some trades will overlap.
- Lagging sectors failed as funds within the day (`2026-12-22-six-intraday-ideas`). Rule 3 is about small companies behind their own industry, over a week.
- Rule 4 is close to `2026-12-22-filing-gaps` (overnight gaps with and without a filing), written the same day, but buys at midday. The two aren't independent.
- Big-move days failed on SPY and QQQ (`2026-12-21-big-move-close`). There the funds are small against the market; in one stock they may not be. `2026-12-22-last-half-hour` buys the losers, rule 5 a winner.

**Details fixed now**
- *Stocks.* Rules 1-3: `us_broad:mid` and `us_broad:small`, point-in-time, dead tickers included, 2016-05-02 to 2026-06-18, $10 or more, at least $25 million a day. Rules 4 and 5: `us_broad:large`, $10 or more. Nobody with a corporate action on the
  session or the one before. *Net of the band* means less the band's median (rule 4: less the average of the 100).
- *8-K times* are the SEC's acceptance times. A filing up to 15 minutes before a close belongs to that session. Rules 1 and 2 need results filed within the last 55 sessions (else the next ones are due and may be the news; rule 2: and none in the last 10).
  Rule 4 excludes results of that session or the one before. Companies that filed no 8-K for 250 sessions (foreign ones) are left out.
- *Slots.* Rules 1-3: at most two new names a session, the strongest first, a tenth of the account each. Rule 4: a fifth each. Rule 5: everything. The rest is cash. If a chosen stock can't be bought, its slot stays empty.
- *Prices.* Rules 1-3 at daily closes, corrected as usual. Rules 4 and 5 decide on the last trade of the five minutes before and buy at the first trade within five minutes (IEX minute bars), and sell at the official close. No half-days.
  Held stocks that stop trading get what the endings table says.
- *Industry* is the SEC's four-digit code, with at least five large or mid caps that day. *Leveraged funds* come from archived listing directories: a stock counts from the day after the first list that shows its fund.
- *Samples.* Rule 4 from 2020-08-03 (first full month of minute bars), rule 5 from 2022-10-10 (first list with such funds). Six sessions with wrong or unadjusted prices (AQB, EVHC, HRI, UHAL) count as a zero return.

**Costs** at 1x: `configs/costs/us_stocks_intraday.yaml`, by volume, price and time of day, plus one cent a sale (1 bp of a $100 position). Average round trip without that cent: 5.7, 5.9 and 7.1 bps for rules 1-3, 7.0 for rule 4 and 4.6 for rule 5 (these two with it).
2x doubles everything.

**Control.** Rules 1-3: the average eligible stock of the same band and tenth by 20-session return, without a signal that day, same five sessions. Rules 4 and 5: the average of the 100 over the same minutes.

**A rule passes if all hold:**
1. mean daily return less control less costs above zero with **t >= 2.58** (Newey-West, 10 lags, days without a position count as zero). That is 5% shared by five rules;
2. above zero at 2x;
3. above zero at 1x in both halves (split at 2021-05-24, 2023-07-11 and 2024-08-14);
4. the account itself earns more than its beta to SPY explains, after costs.

Reported, not required: Sharpe against SPY's with a paired t, deepest fall, worst day, chance of halving within a year. A pass makes a candidate: next would be real quotes at its own trades.

**Trials logged: nine,** the five rules and four contrasts that show whether the reason is the right one: the same fall *with* a filing, the same rise *without* one, the same noon rise without one, and the same late gain without a leveraged fund.
A better number in a contrast is a lead at most.

**What could be seen** (spreads of returns assumed, not measured). With 6% a trade over five sessions and about 2,400 trades, rules 1-3 need roughly 32 bps a trade after costs to reach t = 2.58. Rule 5, at about 1% a trade and 600 trades, needs roughly 11 bps, rule 4
(1.2%, 790 trades) also about 11. Smaller true edges would be missed.

**Expected.** Most likely all five fail. Chance to pass: quiet fall 8%, filing rise 5%, lagging small caps 5%, filing by noon 3%, leveraged-fund close 8%.

**Changed after counting, before any return**
- Rules 1 and 2 got their minimum size: takeover targets fell "3 standard deviations" with tiny moves. They also got the 55 sessions: some companies file results a day or two after publishing them (ANF), so falls on results looked quiet.
- The median replaced the average of the band: one wrong price (AQB, 2017-01-11) had produced 556 false signals.
- Rule 4's threshold went from 1 to 0.5 standard deviations: about 60 trades a year were too few.

## Weaknesses known now

- **The largest companies are missing from rule 4.** For 29 of them (Apple, Microsoft, Amazon and others) only results filings are stored, so a third of the 100 can't give a signal. Their full lists would take about 30 to 60 free requests to the SEC.
- **Costs may be too low for these stocks.** The table prices average stocks near the close; stocks after an extreme day are dearer. The older all-day table charges 9 to 12 bps a side.
- **Filing by noon knew a little too much** (found on 2026-12-22, results unchanged): stocks with a results filing up to 15 minutes before the close were left out, although the purchase is at 13:00. Counted by filing times: at most 5 trades are missing beside its 791, probably none. It failed either way.
- **IEX is one exchange.** 1 to 10% of the noon prices and up to 6% of the late ones are missing, by year, and 18 former or present members have no minute bars at all. Its last trade can be minutes old, which flatters buying after a rise.
- **The purchase is a day late in rules 1-3.** Much of a rebound or a drift may be over by the next close. Small and mid caps have no minute bars here, so an earlier purchase can't be tested.
- Industry codes and the ticker-to-company map are today's. "Quiet" only means no 8-K: a press release or an analyst's downgrade isn't seen.
- Rule 5 covers under four years, mostly COIN, TSLA and NVDA. Fund sizes aren't known, so a stock with a tiny fund counts like one with a huge one; since 2025 there are such funds on more than a third of the 100.
- Rule 3 depends on the period: twice as many trades a year in 2020-2022 as before.

## Commands (main checkout as working directory)

```
S=docs/research_journal/scripts/2026-12-22-frequent-stock-rules.py
uv run --no-sync python $S check           # made-up data, seconds
uv run --no-sync python $S count           # 2 minutes, 2.2 GB; no returns
uv run --no-sync python $S study [run id]  # registers nine trials; was run once
```

## Results (2026-12-22, 17:35 ET): all five falsified

"Edge" is the return beyond the control; a trade before costs, a day of the account after costs.

| | Trades | A trade before costs | Edge a trade (t) | Costs | Edge a day after costs, 1x (t) / 2x | First / second half | Beyond SPY, t | Sharpe, SPY | Deepest fall |
|---|---|---|---|---|---|---|---|---|---|
| 1. Quiet fall | 2,429 | +26.0 | **+14.8 (1.39)** | 6.7 | +1.1 (0.87) / +0.4 | +1.4 / +0.7 | -0.84 | 0.32, 0.89 | -42% |
| 2. Filing rise | 1,614 | -5.3 | -12.0 (-0.57) | 6.9 | -1.1 (-0.94) / -1.5 | -1.1 / -1.1 | -1.79 | -0.13, 0.89 | -41% |
| 3. Lagging small caps | 2,809 | +45.6 | **+17.8 (1.06)** | 8.1 | +1.6 (0.67) / +0.7 | +2.8 / +0.4 | -0.24 | 0.46, 0.89 | -51% |
| 4. Filing by noon | 791 | +3.7 | +0.9 (0.21) | 7.0 | -0.7 (-1.33) / -1.4 | -0.3 / -1.0 | -1.12 | -0.26, 1.00 | -10% |
| 5. Leveraged-fund close (AGGRESSIVE) | 607 | +0.4 | +0.7 (0.15) | 4.6 | -2.6 (-0.87) / -5.6 | +1.7 / -6.9 | -1.09 | -0.54, 1.40 | -39% |
| *Fall with a filing* | 3,218 | +15.6 | -0.1 (-0.03) | 6.7 | -0.9 (-0.62) / -1.7 | | | | |
| *Rise without a filing* | 4,315 | +23.5 | +9.4 (0.54) | 7.0 | +0.2 (0.06) / -1.0 | | | | |
| *Noon rise without a filing* | 7,043 | +0.1 | -1.2 (-0.77) | 7.0 | -7.9 (-5.22) / -14.6 | | | | |
| *Late gain without a fund* | 771 | -0.4 | -0.4 (-0.12) | 5.2 | -4.6 (-1.89) / -8.9 | | | | |

All figures but t, Sharpe and the fall are bps.

- **Rules 1 and 3** are positive after costs at 1x and 2x and in both halves, but not distinguishable from chance (t 0.87 and 0.67; needed 2.58), and neither account beats its own exposure to SPY. The contrast of rule 1 points the expected way
  (+14.8 without a filing, -0.1 with one). Weak hints, not leads: about 32 bps a trade after costs would have been needed.
- **Rule 2** has the wrong sign: rises on a filing did worse than those without one.
- **Rules 4 and 5** earn nothing before costs. Whatever leveraged funds buy near the close isn't visible in the average late move of the day's biggest gainer.
- Rule 5's worst day was -8.6%.

Run: 20261222-223539-875c80d0. Nine trials.
