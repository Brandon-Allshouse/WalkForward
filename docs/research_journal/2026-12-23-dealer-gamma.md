# 2026-12-23: does the last half hour follow the day when option dealers are short?

**Result (2026-12-23): closed.** Run once at 04:17 ET; the result is at the end, the text before it is as it was committed.

**Exploration, no points. Chance to earn money: about 2%.** The days have been used by earlier studies, so this can't be a main test. The best outcome is a lead for a paper shadow.

**Question.** Option dealers who are short options must buy after a rise and sell after a fall. On such days, does SPY go on in the day's direction from 15:30 to 15:59, by more than it costs to trade?

**Why run it at 2%?** It is cheap and it decides something. All data are on this computer, and an effect of the published size would show before costs (t of at least 2.5) in about 97% of cases or more with 1,000 trades, and would pass as a lead in 67 to 87%. It also uses options only as a signal and trades the share, at 2 bps instead of the dollars an option trade costs.

## Pre-registration (written 2026-12-23 04:00 ET, before any sign of dealer gamma or any return of this rule was looked at)

**Known when written, so this is not blind**
- *Published:* [Baltussen, Da, Lammers, Martens 2021](https://www3.nd.edu/~zda/intramom.pdf), "Hedging demand and market intraday momentum", read in part. S&P 500 futures, 1996 to May 2020, table 7: on days after negative dealer gamma the last half hour
  gains 6.63% of the day's move so far (t 4.78), on the other days 0.82% (t 1.03). 48% of the days were negative. Their trading tables leave out costs; they say the S&P 500 future stays positive after a cost of one tick. Their half hour runs to the close, ours stops at 15:59. We found no result after 2020.
- *Ours, against it:* `2026-12-21-big-move-close` measured the same half hour, 2018-05 to 2026-06, SPY and QQQ together. After moves of more than one sigma the trade earned **-0.19 bps** before costs (t -0.12, 1,292 trades), on quieter days +1.14 (t 1.61).
  **Its signal check covered nearly this whole sample:** from 2016-02 to 2026-06 the same trade earned +0.46 bps before costs on 1,588 large-move cases (t 0.36) and +0.66 on the 3,630 others (t 1.17), SPY and QQQ together, so about +0.6 over all days. This study only splits those days another way.
  If 40% of them earned the 4.8 bps a lead needs, the other 60% must have lost about 2 bps. The average over both groups is therefore known; only the split by dealer gamma is new.
  `2026-12-21-intraday-momentum` found -0.4 bps before costs; it used the direction of the *first half hour*. Neither looked at dealer gamma. But days with large moves and days with negative gamma probably overlap, so the full published effect is unlikely here.
- *Looked at while writing the script:* the number of chains and strikes a day, whether the minute bars are there, how our gamma compares with the file's for single contracts, and the open-interest check below. `build` was run twice on the real chains before the commit, for time and coverage (the second time after changes to the script's checks). It printed neither the signs nor which rule applies, and its files were deleted. The rules were not changed after it. An audit and a code review the same night corrected wording, power figures and the order of the steps, no rule.

**Data,** all stored, nothing is fetched

| What | Files | Size |
|---|---|---|
| End-of-day option chains (MIT licence, vendor unknown), read from 2014 | `data/options/eod_public/repo/{spy,qqq,iwm}/options_YYYY.parquet` | 1.5 GB |
| SIP minute bars from 2016 | `data/bars/sip/1Min/symbol={SPY,QQQ,IWM}/` | 0.2 GB |
| SIP daily bars and dividends, only for the dividend adjustment | `data/bars/sip/1Day/`, `data/actions/actions.parquet` | small |

*Sample:* 2016-01-05 to 2025-12-31, because the chains end in December 2025. That is before the research cutoff (today minus 6 months; `study` checks it). 2,492 full sessions.
SPY has a chain for all but 13 of them: three single days, and the last ten sessions of 2025. QQQ lacks 14, IWM 16.

**Dealer gamma, known on day t**
- *Sign (the paper's assumption, its equations 13 to 15):* customers sell calls and buy puts. So dealers own the calls and are short the puts. Dealer gamma = sum over calls of gamma x open interest x 100 x price, minus the same sum over puts. Nobody has checked this against real positions here.
- *Which chain:* only the chain dated on the session before. An older one is never used instead. Without it there is no trade that day, and the day belongs to neither group.
- *Which open interest:* the one in that chain. It describes the close of **two** sessions before t. We checked this for six years of SPY: where a contract's open interest changed, the change was larger than the volume of the row's own day in 37% to 47% of the cases, which can't be,
  but larger than the volume of the day before in only 1% to 9%. So a row shows the number published on the morning of its own date. For day t it is at least a day old, and nothing published on day t is used. That is safe but a little stale; we don't know whether the paper's data has the same delay.
- *Contracts:* 1 to 365 calendar days to expiry from the chain's date, so nothing that expired before t. The gamma comes from the option that is out of the money at each strike. It needs a bid above zero and an ask above the bid; otherwise the strike is left out.
- *Gamma:* computed here with Black-76 from the middle price, without interest. The forward of each expiry comes from put-call parity at the strike where call and put cost the most alike. For contracts with some open interest the median ratio to the file's own gamma is 1.00 to 1.03 (2016, 2020, 2024).
- *A usable chain* has at least 100 such strikes and three expiries. The smallest one in the sample has 617 strikes.

**Which days count**
- A day counts (dealers short) if dealer gamma is below zero. All other days with a chain form the second group.
- *Reserve rule, fixed now:* if that is true on fewer than 15% or more than 85% of the sessions with a chain, the sign doesn't split the days. Then a day counts if dealer gamma, divided by the dollar value of all open interest, is below its median over the 252 usable values before.
  `build` decides this for each fund from the counts alone, before any return. It replaces the sign and isn't tried as well.

**Trade.** One version, no other times or limits tried
- *Move:* from yesterday's close (last minute bar of the regular session, adjusted for dividends) to the close of the 15:29 bar.
- *On days that count:* buy after a rise, sell short after a fall, at the open of the 15:30 bar. Out at the open of the 15:59 bar. Nothing is held overnight.
- *Half-days* are left out. Their close still counts as yesterday's close for the next day.
- *Shorting is off in our accounts.* So **the buying side is the part we could trade**, and it must hold alone.

**Costs:** 1 bp a side, so 2 bps a round trip at 1x and 4 at 2x. The measured spread of these funds is 1.0 to 1.7 bps a round trip.

**Test.** One number for each session, zero without a trade, so all trades of a day count once. Newey-West t of the mean with 5 lags.

**Verdicts**
1. **Lead,** if all of these hold for SPY:
   - after 1x costs above zero with **t of at least 2.5**;
   - above zero after 2x costs;
   - above zero after 1x costs in 2016-2020 and in 2021-2025;
   - QQQ and IWM, each with its own options, above zero before costs;
   - purchases alone above zero after 1x costs. A lead passed mainly by the short sales would not be tradable for us; the t of the purchases is reported next to the verdict.
2. **The effect is there, too small to trade:** t of at least 2.5 before costs, but point 1 fails.
3. **Closed:** anything else. Then dealer gamma isn't tried again for the last half hour of index funds.

**Reported, not judged:** the other days and the difference; sales alone; each year; the slope of the half hour on the day's move, against the published 6.63%; 15:30 to the last trade before 16:00; the share of counted days with a move above one sigma.

**Trials logged: five.** SPY (the run), QQQ, IWM, SPY on the other days, SPY purchases alone.

## Power (arithmetic, no data)

- *Noise:* about 35 bps a trade. The t values of the earlier study imply about 26 bps on quiet days and 43 after large moves.
- *Trades:* about 1,000 if 40% of the days count. The error of the mean is then about 1.1 bps, and a lead needs about 4.8 bps before costs.

| True gain before costs | Expected t after costs | Chance of a lead |
|---|---|---|
| 6 bps (published: 6.63% of a typical move of 0.9%) | 3.6 | 87% |
| 3 bps (half of it) | 0.9 | 6% |
| 1 bp, give or take 1.5 (our guess, given our own results) | -0.9 | **2%** |

With 43 bps of noise, as after large moves, 87% becomes 67%, 6% becomes 4% and 2% becomes 1 to 2%. The chances count only the t. The other bars lower them a little.

**Expected: closed.** That would rule out an effect of the published size, not one of 1 or 2 bps, which costs would take anyway.

## Weaknesses

- The paper uses options on the S&P 500 index and trades futures. We use options on the funds. Their holders may differ, so the sign can be wrong on many days.
- Who holds which side is assumed, not known.
- Only maturities up to 365 days count, the paper takes all. And the sum isn't divided by the fund's market value; for the sign that makes no difference.
- Options opened and closed on the same day never appear in open interest. In recent years they are a large part of the volume.
- The open interest is two closes old when it is used.
- SPY, QQQ and IWM move together, so the replication is weak evidence.
- The engine doesn't run this. A lead would need a strategy first.

## How to run

In the main checkout, on the Windows host, in this order:
1. Commit this entry and the script.
2. `build`. It computes the signals and prints the coverage table; no return.
3. Paste that table into this file, under "Coverage" below, and commit it.
4. `study`, once.

    uv run python docs/research_journal/scripts/2026-12-23-dealer-gamma.py check     # 5 seconds
    uv run python docs/research_journal/scripts/2026-12-23-dealer-gamma.py build     # about 70 seconds
    uv run python docs/research_journal/scripts/2026-12-23-dealer-gamma.py study     # about 15 seconds

- *`study` refuses* if the entry or the script isn't committed as it is; if the signal files were built by another version of the script (`build` stores its SHA-256 in each); if any line of the coverage table, computed again from the signal files, isn't in this entry word for word; or if it has already run.
- *A technical fault doesn't use up the run:* the dates, the signals and all prices are read before the run is marked as started. Nothing about returns is printed until everything is stored.
- Three threads at most for reading, no network. It writes only to `data/dealer_gamma/`, and `study` also to the registry and its run folder.
- The registry is opened only after everything is computed and stored. Don't run `study` while a container may write it: not at minute 50, not during the 16:30 job or a retrain, and not while a study runs in a container (`docker ps` shows it).
  If the registry is locked it tries for five minutes. If that fails, `register` finishes the job without computing anything again.

## Coverage

From `build`, 2026-12-23, 04:17 ET; no return computed.

Rule that decides which days count: SPY sign, QQQ sign, IWM sign. In each cell: days with a chain / gamma below zero / counted.

| Year | Full sessions | SPY | QQQ | IWM |
|---|---|---|---|---|
| 2016 | 250 | 250 / 128 / 128 | 249 / 153 / 153 | 250 / 246 / 246 |
| 2017 | 249 | 249 / 84 / 84 | 249 / 150 / 150 | 249 / 232 / 232 |
| 2018 | 248 | 247 / 139 / 139 | 247 / 215 / 215 | 247 / 219 / 219 |
| 2019 | 249 | 248 / 97 / 97 | 248 / 113 / 113 | 247 / 180 / 180 |
| 2020 | 251 | 250 / 104 / 104 | 250 / 148 / 148 | 250 / 180 / 180 |
| 2021 | 251 | 251 / 79 / 79 | 250 / 161 / 161 | 249 / 210 / 210 |
| 2022 | 250 | 250 / 221 / 221 | 250 / 228 / 228 | 250 / 250 / 250 |
| 2023 | 248 | 248 / 176 / 176 | 248 / 126 / 126 | 248 / 195 / 195 |
| 2024 | 249 | 249 / 118 / 118 | 249 / 99 / 99 | 248 / 167 / 167 |
| 2025 | 247 | 237 / 150 / 150 | 238 / 106 / 106 | 238 / 192 / 192 |
| All | 2,492 | 2,479 / 1,296 / 1,296 | 2,478 / 1,499 / 1,499 | 2,476 / 2,071 / 2,071 |

## Results (run once, 2026-12-23, 04:17 ET, commit 34c526b, run `20261223-091800-9d9a81cb`)

**Closed.** On days after negative dealer gamma SPY went on in the day's direction by 0.8 bps from 15:30 to 15:59. That can't be told from zero (t 0.80), and trading it costs 2. The part we could trade, the purchases, lost even before costs (t -0.29, so not different from zero).

| 2016-01-05 to 2025-12-31 | Trades | Before costs, bps (t) | After 1x (t) | After 2x | After 1x, 2016-20 / 2021-25 |
|---|---|---|---|---|---|
| **SPY, dealers short** (decides) | 1,295 | **+0.80 (0.80)** | **-1.20 (-1.21)** | -3.20 | +0.19 / -2.23 |
| - purchases alone | 718 | -0.37 (-0.29) | -2.37 (-1.83) | -4.37 | -0.98 / -3.48 |
| - short sales alone | 577 | +2.25 (1.49) | +0.25 (0.16) | -1.75 | +1.78 / -0.79 |
| - sold at the close instead | 1,295 | +1.41 (1.27) | -0.59 (-0.53) | -2.59 | +0.79 / -1.61 |
| SPY, all other days | 1,181 | -0.21 (-0.46) | -2.21 (-4.72) | -4.21 | -1.95 / -2.58 |
| QQQ, dealers short | 1,499 | +1.90 (1.91) | -0.10 (-0.10) | -2.10 | +1.05 / -1.35 |
| IWM, dealers short | 2,069 | +0.91 (1.18) | -1.09 (-1.42) | -3.09 | +0.18 / -2.42 |

| Bar for a lead | |
|---|---|
| After 1x costs, t of at least 2.5 | fails |
| Above zero after 2x costs | fails |
| Both halves above zero after 1x | fails |
| QQQ and IWM above zero before costs | holds |
| Purchases alone above zero after 1x | fails |

The second verdict ("there, too small to trade") needs t 2.5 before costs; it was 0.80. So the third holds: closed.

- *Rule used:* the sign, in all three funds. Dealers were short on 52% of SPY's days with a chain, 60% of QQQ's and 84% of IWM's. IWM's 84% is just inside the limit of 85%, so there the sign hardly splits the days.
- *Counted against other days:* 1.0 bps more (t 0.89). It points the same way as published, but can't be told from zero.
- *Slope:* the half hour added 1.8% of the day's move (t 1.03); 6.63% was published.

| SPY by year, before costs | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|---|---|---|---|---|
| Bps a trade | 0.8 | -0.2 | 1.5 | 0.3 | 8.6 | -1.7 | 1.6 | 1.1 | -2.9 | -1.5 |

2020 stands out, but with a noise of 90 bps a trade its t is only 1.09.

### What this could show, and what not

The noise was 37 bps a trade (35 assumed, 43 as the bad case), with 1,295 trades instead of 1,000. So the test was about as sharp as planned: the error of the mean is 1.0 bps.

| 95% range (worked out afterwards from the stored signals and prices, Newey-West errors) | Found | Range | Published |
|---|---|---|---|
| SPY: gain before costs, bps | 0.80 | **-1.2 to 2.8** | about 6.2 (6.63% of our mean move of 0.93%) |
| SPY: gain after 1x costs, bps | -1.20 | -3.2 to 0.8 | about 4.2 |
| SPY: slope, % of the day's move | 1.8 | **-1.6 to 5.2** | 6.63 |
| QQQ: slope | 2.7 | 0.1 to 5.3 | - |
| IWM: slope | 0.6 | -1.8 to 3.1 | - |

Drawing blocks of five sessions 4,000 times gives the same for SPY: -1.1 to 2.9 bps and -1.5 to 5.2%.

- **Excluded:** the published size, for these funds, their own options and these years. Also the 4.8 bps that a lead needed.
- **Not excluded:** a gain of up to about 2.8 bps before costs, so at most about 0.8 after them. Even that could not be proven here.
- *Not shown:* that the paper is wrong. It used index options and futures, mostly older years (1996 to May 2020), and a half hour that runs to the close.
- *Fragile (afterwards):* without the ten largest moves, SPY's slope falls from 1.8% to 0.4%.

**Trials logged:** five, as planned. The registry stood at 32,452 afterwards.

**What stays closed:** "Then dealer gamma isn't tried again for the last half hour of index funds." No other half hours, limits or maturities are picked from these tables, nor the short side from its +2.2 bps.
