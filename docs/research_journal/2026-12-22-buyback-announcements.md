# 2026-12-22: buyback announcements away from earnings

**Question.** A company's board approves a new or larger share buyback, and says so on a day without results. Does the stock beat similar ones over the next five sessions by more than the trade costs?

## Data (no return computed yet)

- **Which filings:** SEC full-text search for 8-K documents with one of eight phrases (such as "new share repurchase program"; the list is in the script), 2016 to 2026-06-22.
- **When:** the acceptance times of all 8-Ks already stored for the earnings study (`data/earnings_broad/evidence`), joined on the accession number.
- **Counts:** 2,909 filings of our companies contain a phrase; 960 are announcements alone (Item 7.01 or 8.01, and none about results, deals, debt, restructuring or managers);
  731 have no results within 8 days; 724 are not a repeat within 60 days; 709 have a ticker on the day (27 to 86 a year). Price, band and tradability take away more.
- **Tags:** the filings' texts can't be read automatically (www.sec.gov refuses generic clients). 20 random events from 2018 on are checked against press releases, returns unseen.
  Gate: of those found, at least 80% must be a new or larger buyback, else the study is not run.

**Tag check (14:03 ET, returns unseen): gate passed, narrowly.** 17 of 20 announce a new or larger buyback (85%; with 20 events the true share could be anywhere from about 62% to 97%). In 11 it is the main news, in 6 it comes with other
news (an acquisition, a debt or preferred offering, an investor day, a dividend change, a sale). 3 are wrong: old programs mentioned in passing (URBN, HCC) and a proxy filing (CP); URBN is also a results filing without
Item 2.02. Two press releases came out the day before the filing (ASB, CATM). About half of the rows rest on search excerpts, not on opened pages. The filter is left as it was.

## Pre-registration (written 2026-12-22 14:00 ET, before any return of these events was computed)

**Known when written.** Published: +1.76% over days -2 to +2 and +0.56% over days +3 to +10 (a master's thesis, 2015-2022, before costs), and a paper that calls such drift earnings drift in disguise.
Earnings drift failed here in every size group, so results days are left out.

**Trade.** As in the insider study: a filing accepted at least 15 minutes before a session's close belongs to that session, a later one to the next. Buy at that session's close, sell five sessions later at the close.
Large, mid and small bands, tradable, $10 or more, no event of the same company still held. Two share classes of one company count once.

**Control.** Same band, same day, same decile of return over the 20 sessions before, no event that day. The jump on the day of the announcement is *not* matched: a reversal of it would count against us.

**Costs.** `configs/costs/us_stocks.yaml`, the measured half-spread each side; 2x doubles it.

**Primary test.** Calendar-time portfolio of open positions, return less control less costs. All must hold:
1. mean above zero at 1x with a Newey-West t >= 2 (5 lags);
2. mean above zero at 2x;
3. mean at 1x above zero in 2016-2020 and in 2021-2026;
4. bought one session later, the gross mean is still above zero.

**Information, logged as trials:** each band; holds of 1, 10 and 20 sessions. A better number there is a lead, not a pass.

**What it can detect.** Only 436 of the 709 events are members of a band on the day (counted by a review; corrected at 14:40 ET, before the run: the first text assumed 600). With a five-session standard deviation near 5% the standard error is
at least 24 bps an event: only an edge of about 50 bps after costs would reach t = 2. A smaller true edge
would be missed, so a failure means "not large", not "nothing".

**Known weakness.** "No results within 8 days" also looks forward. Report dates are normally announced in advance, but the filter uses the actual ones.

**Expected.** Failure. Gross 20 to 50 bps against 12 to 20 of costs.

## Results (2026-12-22, 17:33 ET): falsified

415 events. "Net" is the calendar-time portfolio, a day, return less control less costs.

| | Events | Beyond control, bps an event (median) | Costs | t before costs | Net bps a day (t) | Net at 2x |
|---|---|---|---|---|---|---|
| **Primary, five sessions** | 415 | -11.4 (-27.0) | 17.7 | -0.10 | -4.1 (-0.85) | -7.7 |
| 2016-2020 | 184 | +0.8 (-11.8) | 18.7 | 0.29 | -2.0 (-0.32) | -5.8 |
| 2021-2026 | 231 | -21.2 (-30.8) | 16.9 | -0.34 | -5.9 (-0.81) | -9.3 |
| Bought a session later | 415 | -17.4 (-21.9) | 17.7 | -0.46 | -5.9 (-1.16) | -9.5 |
| *Large / mid / small* | 19 / 117 / 279 | +89.6 / +18.7 / -31.0 | 12.0 / 12.1 / 20.4 | 1.05 / 0.10 / -0.31 | t 0.92 / -0.20 / -1.02 | |
| *Held 1 / 10 / 20 sessions* | 415 | +7.7 / -11.3 / -29.6 | 17.7 | 1.17 / 0.55 / -0.20 | t -0.49 / 0.05 / -0.57 | |

- None of the four conditions holds. On average the stocks rise 139 bps on the day of the announcement itself, and nothing follows at the close or later.
- The large band's +90 bps are 19 events with a negative median: chance.
- With this few events an edge below about 50 bps would not have been seen; here the average is negative, so there is no sign of one.

Run: 20261222-223313-d98c07e9.
