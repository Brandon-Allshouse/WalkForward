# 2026-12-22: following the short trend in bitcoin and ether, held through US funds

**Question.** Does owning a bitcoin fund only while bitcoin has been rising over the last one to four weeks beat always owning the same average amount of it? Ether is the replication. (Aggressive track.)

**Reason.** Papers report that crypto's returns over the last one to four weeks predict the next ones, explained by slow learning and attention. Most of our ideas die on costs; here a trade costs a few basis points against daily moves of about 4%.

## Pre-registration (written 2026-12-22 19:06 ET, before any return of these rules was computed)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 65 seconds after it, and the entry had not been committed when it ran. That no return was seen before the rules were fixed rests on our word.

**Known when written.** Bitcoin rose enormously, and its crashes of 2018 and 2022 are famous. So "it made money" and "it fell less in 2022" are close to known in advance and prove little. The test is only about **timing**: is the money in on better days than average?
The literature, read as search extracts only (the papers' own pages refused automated reading):
- Liu and Tsyvinski, "Risks and Returns of Cryptocurrency" (NBER 2018, RFS 2021): time-series momentum for bitcoin, ether and ripple at one to four weeks.
- Detzel, Liu, Strauss, Zhou and Zhu (Financial Management 2021): the ratio of price to its moving average (5 to 100 days) predicts daily bitcoin returns. That 20 days is one of their settings is from memory, **unchecked**.
- Han, Kang and Ryu: strong time-series momentum, but mostly in bull markets. A 28-day lookback held for five days, with Sharpe 1.51 against 0.84 for the market, is from memory, **unchecked**.
- Against: another study finds no out-of-sample predictability for bitcoin from technical rules; a Coinbase note (2022) had its trend rule behind plain holding in most quarters from early 2021 to mid-2022.

**Data.** Hourly BTC-USD and ETH-USD trades from Coinbase's public market data (no key), 2015-07 and 2016-05 to 2026-06-18, in `data/crypto_trend/`. Judged from 2015-09-01 and 2016-07-01.
Its terms allow personal or research use and forbid passing the data on (read as a search extract; the page itself refused). The files stay local.

**What a fund holder gets.** Prices only on US sessions: the last trade before the session's close (16:00 New York, 13:00 on half-days) and before 10:00. Weekend and night moves hit whoever holds over them. The fund's fee of 0.25% a year is taken off for every calendar day held.
IBIT exists since 2024-01 and ETHA since 2024-07; before that the fund is **imagined**.

**Rules** (all or nothing; the rest in T-bills; no other setting was tried):
1. **Four weeks:** at the close of each week's first session, own the fund if the coin is above its price 28 calendar days earlier at the same clock time.
2. **One week:** the same with 7 days.
3. **20-day average:** at every close, own it if the coin is above the mean of its last 20 daily prices (today included, weekends too, same clock time).

Traded at 10:00 of the next session. The weekly rules decide on the first session, not on Friday, so the weekend is in the price they see and no weekend passes before the trade.

**Holding limit.** Each decision covers at most five sessions, but an unchanged signal keeps the position, for months if need be. If the owner wants every position really sold after five sessions, the row `sharpe_renewed` charges a sale and a repurchase every week. **This needs the owner's decision before any paper trade.**

**Costs.** 5 bps of the traded amount a side (2x: 10). iShares lists a median quoted spread of 2 bps for both funds, about 1 a side; not measured at 10:00.

**Benchmarks.** The coin held throughout (less the fee), SPY, and a **constant mix** of coin and T-bills with the rule's own average exposure in that period, rebalanced daily for free. The mix has the coin's Sharpe by construction, so the rule must beat it in two ways: more return at the same average exposure, and a higher Sharpe.

**A rule passes if all hold on daily returns above T-bills:**
1. Bitcoin, whole period: return above the mix with Newey-West t >= **2.39** (2.5% one-sided, shared by three rules).
2. The same is above zero at 2x costs, and the Sharpe is above the coin's at 1x and 2x.
3. Return above the mix and Sharpe above the coin's in both periods: to 2020 and from 2021 (the year two of the papers appeared in journals).
4. Maximum drawdown smaller than the mix's at 1x and 2x, whole period and from 2021.
5. Ether: return above the mix and Sharpe above ether's, whole period and from 2021.
6. Sharpe above SPY's at 1x and 2x, whole period and from 2021.

Otherwise it is falsified. "Beats SPY" may only be said if the paired t against SPY is also >= 2.39.

**Also reported:** worst day and week, longest time under water, every calendar year, and a $1,000 account whose idle cash earns nothing (end value, lowest value, biggest fall in dollars). Taxes are left out; they would be short-term gains.

**Trials logged:** six (three rules, two coins).

### Counted before any return (script `count`)

| | Sessions | Prices older than an hour | Volatility | Invested, rules 1 / 2 / 3 | Switches a year |
|---|---|---|---|---|---|
| Bitcoin | 2,715 | 3 of 5,430 | 65% | 58 / 54 / 55% | 11 / 27 / 31 |
| Ether | 2,505 | 1 of 5,010 | 92% | 52 / 52 / 50% | 11 / 26 / 32 |

- **The conversion fits:** real daily returns against the coin less the fee have a correlation of 0.9997 for both funds; the yearly gap is -38 bps (IBIT, 610 sessions) and +7 bps (ETHA, 478).
- **The prices fit:** at 2,619 moments since 2021 Coinbase and Alpaca are a median 1.6 bps apart, 99% within 15. The largest gaps (up to 5%) are in May and June 2023, where Alpaca's price looks like the wrong one.
- Coinbase published no trades for 15 hours on 2018-08-10; the 10:00 price that day is 13 hours old. The limit for old prices was raised from 6 to 14 hours because of it.

### What it can detect

With 80% power, and treating days as independent, the smallest detectable gain over the constant mix is **32% a year for bitcoin** (a Sharpe gain of about 0.65) and 47% for ether (0.7). From 2021 alone it is 45% and 64% (nearly 1.0).
The gain I remember from the literature (0.67, unchecked) is only just detectable, and published effects usually shrink. **A plausible smaller effect, say 0.3, would most likely be missed.** A failure therefore doesn't show that trends in crypto are worthless; a pass would need an effect as large as the published one.

**Expected.** All three fail, most likely on condition 1, and probably on condition 3 or 6 from 2021 on. A smaller drawdown than the coin's is likely, but smaller than the mix's is not. I'd give any one rule about a 5 to 10% chance (a guess).

**Weaknesses**
- One history: bitcoin and ether move together, so ether is a weak replication, and there are only a few big up and down swings.
- The rules were published on part of these years; only 2021 onwards is mostly fresh, and it is too short to decide alone.
- Both coins were chosen because they survived and got funds.
- On a very volatile asset, all-or-nothing positions have large falls of their own; a $1,000 account must be able to bear them.
- Coinbase trades stand in for a fund's price; in a crisis, or in the years before the funds, a fund could have strayed further.

*Added after the audit:* the 45% and 64% use the volatility of the whole period. With that since 2021 (58% and 76%) they are about 40% and 53%.

## Results (run once, 2026-12-22 19:07 ET): all three falsified, rule 1 the closest

Run `20261223-000705-5a98f8ca`, six trials. "Gain" is the return a year above the constant mix with the same average exposure, at 1x.

| Rule | Gain, bitcoin (t; needed 2.39) | To 2020 / from 2021 | Sharpe: rule / coin / SPY | The same from 2021 | Worst fall: rule / mix | Ether: gain (t), whole / from 2021 |
|---|---|---|---|---|---|---|
| 1 four weeks | +21.8% (2.17) | +27.3% / +12.2% (1.05) | 1.28 / 1.08 / 0.75 | 0.65 / 0.47 / 0.72 | -70% / -61% | +33.2% (2.18) / +31.7% (1.97) |
| 2 one week | -1.2% (-0.11) | +3.7% / -8.1% | 0.77 / 1.08 / 0.75 | 0.15 / 0.47 / 0.72 | -80% / -58% | +8.3% (0.52) / +12.0% (0.72) |
| 3 20-day average | +22.1% (2.22) | +37.2% / +3.8% (0.34) | 1.26 / 1.08 / 0.75 | 0.46 / 0.47 / 0.72 | -66% / -59% | +52.6% (3.30) / +18.1% (1.09) |

| Rule | Conditions met |
|---|---|
| 1 | 2 (costs), 3 (both periods), 5 (ether). Missed: 1 (t), 4 (smaller fall than the mix), 6 (SPY's Sharpe from 2021) |
| 2 | none |
| 3 | 2, 5. Missed: 1, 3, 4, 6 |

- **Rule 1 is the closest, and it still fails three conditions.** Its timing gain has the right sign in both periods and in both coins, but t is 2.17, not 2.39. Ether is not independent confirmation, because the two coins move together.
- **From 2021, the period that matters now, bitcoin's gain is not significant** (rule 1: t 1.05) and the Sharpe is below SPY's. Most of the profit came before 2021, when the fund didn't exist.
- **It does not protect as hoped.** Rule 1 fell less than the coin held (-70% against -83%), but more than simply owning a smaller, constant amount (-61%). In 2022 it lost 50%, the coin 64%.
- **Costs don't matter:** 2x costs change the yearly gain of rules 1 and 3 by 0.6 to 1.6 points over the whole period, up to 1.8 since 2021.
- **No paired t against SPY is above 1.77,** so nothing here "beats SPY".
- The $1,000 accounts end at $274,300 (rule 1) or $235,700 (rule 3) over the whole period; that is mostly bitcoin's own rise, in years when no fund existed. From 2021 rule 1 turned $1,000 into $2,992 and rule 3 into $1,936.

**Decision:** falsified; the bars are not moved afterwards. As written beforehand, the test could only find a very large effect, so rule 1 is undecided rather than disproved. These years can't be used again to test it.
The only honest continuation is rule 1, unchanged, on days after 2026-06-18. At about 11 switches a year that would take years to decide, so it doesn't get a tracking place now.

From the main checkout: `uv run --no-sync python docs/research_journal/scripts/2026-12-22-crypto-trend.py study`
