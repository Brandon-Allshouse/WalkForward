# 2026-12-22: company insiders buying their own stock

**Question.** After 34 studies of prices, volumes and filing dates without an edge that survives costs, does new information help? Officers and directors must
report purchases of their own company's stock on SEC Form 4, usually within two business days. Do these stocks beat similar ones over the next five sessions, by more than it
costs to trade them?

## Data (checked before any return was computed)

`ZipLime/insider-trading` on Hugging Face, revision 6c2a612 (Apache-2.0), built from SEC EDGAR: every Form 4 transaction with the time EDGAR accepted it.
Open-market purchases (code P), 2015 to 2026-06-22: 378,176 rows.

- **Times:** for 45 random companies all 818 filings exist at data.sec.gov with the identical acceptance time.
- **Content:** a second copy (`XOOMAR/sec-form-4-insider-transactions`) is complete only from 2020. All 96,763 of its filings are in ours; 97.2% have the same number of shares.
- **Time of day:** 56% of the purchase filings arrive after 16:00 ET, 37% during the session.
- **Tradable events** (officers and directors, reported within 5 days, $100,000 or more a company and day): about 2,275 in the mid band (ranks 101-500) and 5,253 in the small one
  (501-1500), 2016-2026. The large band has 668, too few.

## Pre-registration, stage 1 (written 2026-12-22 ~11:15 ET, before any return was computed)

*Added after the audit of 2026-12-22:* the time is wrong. The registry logged this run at 11:12:32 ET, before "~11:15", so the rules' time can't be proven and rests on our word. `purchases.parquet` was also written again at 11:14:32, after the run.

**Known when written.** Published: about +2% in the five days starting with the filing (Kravet and Lee, 2003-2022; whether the filing day counts isn't said), and a claim that the
market absorbs most of it before outsiders can act. So the gross effect is expected; what is left at a price we can get is not known.

**Event.** Original Form 4, non-derivative purchase with a price, by an officer or director, at most 5 calendar days after the trade, at 0.6 to 1.67 times the last close (typing errors, private
deals). The same trade reported by several people counts once. Summed by company and session; $100,000 or more.

**Session.** A filing accepted at least 15 minutes before a session's close belongs to that session, a later one to the next.

**Trade.** Buy at that session's close, sell five sessions later at the close. Member of the mid or small band and tradable on the day, raw price $10 or more, no event of the same company
in the five sessions before (it is already held). A company that stops trading gets its recorded ending.

**Control.** Stocks of the same band, eligible the same day, in the same decile of return over the 20 sessions up to the day before. Insiders buy after falls, so a plain market
average would credit them with ordinary rebounds. Stocks with an event that day are left out of it.

**Costs.** The measured half-spread by liquidity and price (`configs/costs/us_stocks.yaml`), each side; 2x doubles it.

**Primary test.** Mid and small pooled. Calendar-time portfolio: each day the average, over open positions, of the stock's return less its control group's, less costs. All must hold:
1. mean above zero at 1x with a Newey-West t >= 2 (5 lags);
2. mean above zero at 2x;
3. mean at 1x above zero in both bands, and in 2016-2020 as well as 2021-2026;
4. bought one session later, the gross mean is still above zero (otherwise it is a race we lose).

**Information, logged as trials:** holds of 1, 10 and 20 sessions; $500,000 or more; two or more people on the same day; a CEO or CFO among the buyers. A better number there is a lead for a new
study, not a pass.

**Stage 2, only if stage 1 passes:** the rule as a strategy through the engine against SPY, with 10 positions, registered separately. Beating similar stocks is necessary, not
sufficient: the project's bar is SPY.

**Expected.** Gross excess 20 to 60 bps, costs 25 to 45: a coin toss, more likely to fail in the small band.

## Results, stage 1 (2026-12-22): falsified (rules 1, 2 and 3)

5,414 events. Per event, in bps: return over five sessions less the control group's. Per day: the calendar-time portfolio, which weights days and not events, so
the two can differ in sign.

| | Events | Gross (median) an event | Cost | Gross t | Net a day 1x (t) | Net a day 2x |
|---|---|---|---|---|---|---|
| **Primary** | 5,414 | 3.7 (0.3) | 17.7 | 1.14 | -1.2 (-0.54) | -4.7 |
| Mid band | 1,755 | -8.4 (-17.6) | 12.1 | 0.07 | -2.2 (-0.71) | -4.6 |
| Small band | 3,659 | 9.5 (6.1) | 20.4 | 2.07 | 1.2 (0.45) | -3.1 |
| 2016-2020 | 2,587 | -22.4 (-10.3) | 19.2 | 0.22 | -3.3 (-1.18) | -7.1 |
| 2021-2026 | 2,827 | 27.6 (7.9) | 16.4 | 1.19 | 0.4 (0.14) | -2.9 |
| One session later | 5,414 | -11.8 (-8.1) | 17.7 | 0.21 | -3.1 (-1.46) | -6.7 |
| *Hold 1* | 6,352 | 12.5 (5.2) | 17.8 | 3.45 | -5.0 (-1.34) | -22.7 |
| *Hold 10* | 5,030 | 6.3 (-3.5) | 17.7 | 2.32 | 1.8 (1.13) | -0.1 |
| *Hold 20* | 4,717 | 0.8 (-11.5) | 17.7 | 1.09 | 0.3 (0.26) | -0.7 |
| *$500,000 or more* | 2,213 | 16.3 (2.8) | 17.0 | 2.31 | 3.7 (1.20) | 0.3 |
| *Two or more people* | 833 | -14.2 (-21.2) | 18.2 | 0.27 | -2.3 (-0.49) | -6.0 |
| *CEO or CFO* | 1,588 | 21.0 (13.8) | 18.2 | 2.66 | 5.4 (1.57) | 1.7 |

Rule 4 holds only in calendar time (t 0.21); per event the late entry is negative. Stage 2 is not run.

- **We arrive too late.** The stocks had fallen 5.6% in the 20 sessions before, then rose 1.35% on the session that ends with our purchase.
- **Checked by hand:** COTY 2017-03-17, LYV 2020-03-13 and COP 2023-02-21 against the raw filings and closes: sessions, dollar values and returns agree.

### Where the first day's rise happens (exploratory, after the verdict; one more trial)

4,306 events whose filings all arrived after the previous close and by 09:15 ET, so the opening price already knew them:

- the opening price is 112 bps above the previous close: not available to anyone who reads the filing;
- **from the opening price to the close they gain another 27.3 bps over SPY** (median 13.2; gross t by day 5.88), positive in each of the 11 years (4 to 56 bps).
- Costs decide. With the table's opening multiplier of 4.5 a round trip is 48 bps and the net t is -3.84. At the normal spread it would be 17.6 bps. The opening-auction study
  measured about 5.5 bps a side in the most liquid tier, where the 4.5 is too harsh; it says nothing about these smaller stocks.

This is a lead, not a result: SPY is a loose control for smaller stocks that have just fallen, and it was found by looking. A new pre-registered study has to buy at the real quotes of
these events, against matched stocks.

*Correction, added 2026-12-22 (results unchanged):* the 4,306 events were filtered by the **same day's** close ($10 or more), which nobody knows at the open. Five that closed below $10 are missing: OPK (2016-06-07 and 2016-08-10), MAC (2020-03-16), KIM (2020-03-18) and SOFI (2022-03-07).
25 whose previous close was below $10 are included, because they closed at $10 or more. Both flatter the 27.3 bps, probably by a few bps (an estimate by arithmetic; no new return was computed). The five-session study above isn't affected: it buys at that close.
A second filter also knew too much: a day was dropped when another purchase in the same company was filed after 09:15 that day. That concerns 35 events of $100,000 or more. The direction is unknown and the effect small, about 1 bps at most unless they were extreme.

**Weaknesses.** Tickers are those written on the filing: 13% of the priced purchases match a stock in our three bands, the rest are smaller stocks or unmatched. The control matches past return and size band only.

Run: 20261222-161232-72dc85a3. Ten trials (primary, two bands, three holds, three subsets, open to close); the registry counts 27,123.
