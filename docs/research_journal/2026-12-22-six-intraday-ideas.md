# 2026-12-22: six intraday ideas on index, sector and bond funds, one screen

**Question.** The intraday tests so far were mostly price patterns of stocks and QQQ. Do scheduled flows, panics or lagging sectors pay within the day?

## Pre-registration (written 2026-12-22 15:46:20 ET, before any of these rules was computed here)

*Added after the audit of 2026-12-22:* this time can't be proven. The first trial was logged 107 seconds after it, and the entry entered git at 18:09 ET, after the results. That no return was seen before the rules were fixed rests on our word.

**Screen.** 2016-05-02 to 2020-12-31 and 2021-01-01 to 2026-06-18, separately. Net return of the trading days at 1x: mean t >= 2 in both, above zero at 2x in both, and beyond the traded fund's (rule 4, 5: the nine sectors' average)
own return over *the same minutes on all days*, difference t >= 2 over the whole span. One version each. SIP minute bars; a signal uses closed minutes, the trade fills at the next minute's open; out at the last minute's close. Flat every night.

1. *Bond auctions:* dealers sell before a 10- or 30-year Treasury auction (bids close at 13:00) and cover after. Hold TLT from 13:05 to the close on those days.
2. *Month-end pressure:* the month's loser of SPY and TLT (judged with four sessions left), only in the last hour of the month's last session (half-days too).
3. *Panic opening:* SPY opens at least 1% below the last close: hold it from 10:00 to the close.
4. *Lagging sector:* at 11:30, buy the weakest of nine sector funds since the open; hold to the close. Every full or half day.
5. *Leading sector:* at 10:00, buy the strongest of the nine since the last close; hold to the close.
6. *Midday crash (AGGRESSIVE):* SPY is at least 1.5% below the last close at 12:00: hold it at three times to the close (a model of UPRO: three times the return of the minutes held).

**Known when written.** Rule 2's sample is small (about 120 days) and overlaps with the month-end studies of today, which found that the last close matters. Trends after big moves failed on SPY and QQQ (2026-12-21-big-move-close).

**Costs a side:** SPY 1 bp, TLT 2, sectors 2, rule 6 five (1 bp three times, plus 2). 2x doubles them.

**Trials logged:** 12. **Expected.** None passes both periods.

## Results (2026-12-22): none of six passes, none is close

Net bps a trading day at 1x (t).

| Rule | Days | 2016-2020 | 2021-2026 | Difference to the same minutes on all days, t |
|---|---|---|---|---|
| 1. Bond auctions | 330 | -4.3 (-1.04) | +2.1 (0.91) | -0.53 |
| 2. Month-end pressure, last hour | 121 | -12.5 (-3.57) | +6.7 (1.31) | -0.69 |
| 3. Panic opening | 120 | -26.2 (-0.79) | +14.1 (1.34) | -0.10 |
| 4. Lagging sector | 2,548 | -7.2 (-3.71) | -6.0 (-3.11) | -5.13 |
| 5. Leading sector | 2,548 | -0.3 (-0.11) | -3.4 (-1.34) | -1.40 |
| 6. Midday crash, three times | 103 | -117.2 (-2.03) | -39.4 (-1.30) | -2.26 |

- **Lagging sectors keep lagging** (-3.2 and -2.0 bps gross), too little to trade the other way after costs.
- **Midday crashes tend to get worse by the close.** Selling short would have earned it here, but that is a rule read off these numbers: a new, separate test at best, on 103 days, and trends after big moves failed before.
- Rule 2 doesn't confirm the month-end story within the last hour: no gain before 2021.

**Before the run:** two stops, a style fix and the auction file's format; no result had been computed.

Run: 20261222-204807-585dc41b. 12 trials; the registry counts 27,215.

**Added later on 2026-12-22, rule 1:** the auction file doesn't mark inflation-linked bonds, so about 84 of the 330 days are auctions of those, not of ordinary bonds (a helper's count). The 20-year auctions held since 2020 are left out. Whether the result would differ was not checked, and the rule is not run again.
