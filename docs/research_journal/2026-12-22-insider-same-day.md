# 2026-12-22: buying at the open after an insider purchase, selling at the close

**Closed without a run (2026-12-23).** `2026-12-22-insider-real-costs` said stop: at real quotes the 3,100 seen events keep 1.1 bps more than SPY after costs, 17.1 were needed. As fixed below, "If that says stop, the idea is closed." So the second sample gets no main test in January and stays unmeasured. Don't run this script after 2027-01-01 either.

**HOLD (added 2026-12-22, now replaced by the line above): don't run this before 2027-01-01, and not with the present script.** The second sample (1,692 events, never measured from open to close) is the only part that could still earn a research pass (SPEC §7.2), and running it earlier uses it up.
The script computes the main sample and the second one in the same command, so it now refuses to run the study. The 3,100 events already seen are looked at in 2026-12-22-insider-real-costs, with its own rule. If that says stop, the idea is closed. Otherwise a new entry makes the second sample a main test for 10 points in January 2027.
The rules below are unchanged.

**Question.** The first insider study (2026-12-22-insider-purchases) found by looking that stocks keep rising from the open to the close after an after-hours filing. Does that survive
matched controls and the prices one could really have paid?

## Pre-registration (written 2026-12-22 13:49 ET, before any quote, auction price or control return of these events was fetched or computed)

**Known when written.** 4,306 events: +27.3 bps from open to close over SPY before costs (median 13.2, t 5.88), positive in all 11 years. So the gross rise in this sample is *not* new evidence: it is
how the idea was found. New are the controls, the real prices, and the second sample below. By liquidity or by band the open-to-close return was not looked at.

**A flaw of the lead, fixed here.** It kept stocks at $10 or more at the *same day's* close, which is not known at the open. Here: the previous close. (Of the 6,791 stored events 34 had a
previous close below $10; the reverse, stocks that fell below $10 that day and were dropped, was not counted.)
It also used the daily bar's open, which is the first trade on any exchange and not the auction's price in half of the cases (2026-12-22-opening-auction-cost).

**Event.** As in the first study (original Form 4, officer or director, non-derivative purchase at a price of 0.6 to 1.67 times the last close, at most 5 days after the trade, joint reports once,
summed by company and session), counting only filings accepted from the previous close to 15 minutes before the open. Tradable member of its band, previous close $10 or more.
No rule about earlier events: nothing is held overnight.

**Changed at 14:40 ET after an independent review of the code, before any price was fetched.** (1) The first version dropped a company when another of its filings arrived later in the session, which nobody
knows at the open (about 1% of events). (2) Tickers reused by another company are left out where our ticker table shows it (19 of about 3,900 events). (3) A and B get separate verdicts.

**Samples.**
- *Main:* mid and small band, $100,000 or more, and average dollar volume of $50 million or more a day (60 sessions, up to the day before), the tiers with a half-spread of 6 or 9 bps. Only these can be cheap enough.
- *Second sample, never looked at from open to close:* the same volume floor, but purchases of $25,000 to $100,000 in the mid and small bands, and $25,000 or more in the large band.

**Trades,** two ways to buy, both sold in the closing auction of the same day:
- **A, opening auction** at the listing exchange's official price. Charge: the table's half-spread, each side.
- **B, 09:31:00,** at the ask then quoted (SIP). Charge: the real half-spread at that moment, and the table's half-spread at the close. If the stock has not opened or shows no valid
  quote within 60 seconds, no trade (counted).

2x doubles every charge. A valid quote has a bid above zero, an ask above the bid, and a spread below 5%.

**Control.** Up to 5 random stocks (seed 20261222) of the same band and volume floor, eligible that day, in the same decile of return over the 20 sessions up to the day before, without any insider
purchase of $25,000 or more that session. Their return runs over the same interval, from the auction price (A) or the midpoint (B), to the official close, with no costs.

**Series.** Each session with an event: the mean over its events. t values are Newey-West with 5 lags over those sessions.

**Rules.** A way of buying passes if all hold, in the main sample unless stated:
1. return less control, less costs: mean above zero at 1x, t >= 2.25 (two ways are tried, so 2.24 and not 1.96 is the 5% line);
2. the same above zero at 2x;
3. the same at 1x above zero in 2016-2020 and in 2021-2026;
4. the stock's own return less costs, *without* the control, above zero: a real account would hold the stock alone;
5. second sample: return less control before costs above zero with t >= 1.65 (one-sided 5%). Without it the effect may be the luck of the search.

**If one passes:** a candidate, not a winner. Next would be the rule as a strategy with a fixed number of positions against SPY, then paper trading. Official auctions can't be tested on paper
(the broker simulates them against quotes), so A alone would also need small real orders, later and only with the user's approval.

**Information, logged as trials:** buying at 09:35 and at 09:45; only the $100 million tier; every volume tier; $500,000 or more. A better number there is a lead, not a pass.
Not trials: the opening gap, the size of the auctions, and the real spread at each time.

**Expected.** Failure, more likely than not. For A about 27 bps before costs and controls against 15 at 1x and 30 at 2x, so rule 2 needs liquid stocks to rise *more* than the average, and usually they rise
less. For B the spread at 09:31 is about four times the daytime one, so about 35 bps.
