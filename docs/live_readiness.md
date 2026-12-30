# What is missing before a first live account of about $1,000

*Since 2026-12-24 the plan is $1,000 to $10,000 once a good strategy is found, depending on the confidence in it, in the steps of SPEC 12.4: each step at most doubles the money, after two months or more with results as expected, no incidents and a new approval. The examples below stay at $1,000, the smallest amount.*

A review of 2026-12-23, by reading the code (commit b7b2e89) and Alpaca's public pages. Nothing was run for it, and no account was asked. Live trading stays off; the rules for switching it on are in [`SPEC.md`](SPEC.md), section 12.

**Verdict: not ready.** The order book and the recovery after a crash look solid in the code. Missing are mainly: what happens to open positions when something stops, sizes and limits that fit $1,000, and company events such as splits.

**Judgement, not measurement:** how likely a gap is, its size of work, the order of the table, "must" or "can wait", and the losses in the examples. File and line refer to b7b2e89, under `walkforward/live/` unless noted. *Sleeve* = a strategy that places paper orders, with a paper account and an order book of its own.

## Gaps, largest possible loss first

| # | What happens | Example at $1,000 | Likely? | Simplest remedy | Work | When |
|---|---|---|---|---|---|---|
| 1 | **Computer or runner off: nothing sells.** The opening-range sleeve's stop is an order for one day; the other sleeves have none at the broker. No stop button on the phone (SPEC 12.6) | Fully invested, the market falls 8%: -$80. One 10% position that halves: -$50 | High over a year on a home computer | A computer that is always on, an outside check that alerts the phone, a page on closing by hand in Alpaca's app; then day stops, renewed each morning | Large | Must |
| 2 | **A halt cancelled protective stops** and ended the loss check and the exit before the close (`runner.py:247, 370, 805-811`). *Remedy built 2026-12-23, running from version 791ee63 on* ([progress](progress_archive.md#a-halt-keeps-the-stops-and-the-loss-limit-runs-all-day-2026-12-23-merged-with-pr-55-running-since-deployments)) | A mismatch at 11:00, $1,000 held overnight without a stop, a gap of 5%: -$50 | Medium | A halt keeps orders that only close a position, and goes on protecting. An unfinished loss exit goes on the next day | Medium | Must |
| 3 | **The daily loss limit hardly covered daily sleeves:** checked at 09:20 and 09:45 only, against the last close (`runner.py:736, 776, 990`). *Remedy built 2026-12-23, running from version 791ee63 on.* **Open:** a limit on the loss since the account's high; its number is a human decision | $1,000 at 09:45, $900 at the close: a 5% limit never trips, that day or the next | Certain on such a day | Check at every reconciliation, with a second look before it sells | Small | Must |
| 4 | **Splits, mergers, new symbols.** An exit takes its shares from the broker (`runner.py:700-705, 938`). If that is still the old number after a reverse split, it sells too many | 20 shares at $5; after 1:10 it should be 2 at $50. Selling 20 is a sale of $1,000, 18 shares too many. Alpaca may refuse it; don't rely on that | Rare per stock, near certain over years | *Partly built 2026-12-23, running from version 791ee63 on:* a check at 09:20, and one for `flatten`, the loss limit and shares held over a night. **Open:** no answer from Alpaca (the exits go out, with a warning), mergers, spin-offs; for the second check also the days after a split's first, and new symbols | Medium | Must |
| 5 | **The live limits don't exist.** The approved amount of money is stored but used nowhere (`approval.py:29`). Weekly loss, orders a day and automatic cuts (SPEC 12.4) are missing, and so is the connection to a live account | $1,000 approved, $5,000 in the account: a 10% position is $500, not $100 | High once more money is paid in | Size from the smaller of the two; add the limits. The numbers are a human decision | Medium | Must |
| 6 | **Exits that don't fill wait a day.** Unfilled daily orders are cancelled at 09:45, exits too (`runner.py:760-771`). A refused exit is only a warning (`:448-452`) | A $100 position opens 5% lower, below the 3% limit, and is held another session. Another -10%: about -$10 | Medium, and in falling markets | Give exits a new price once or twice after 09:45; make a refused exit a critical alert | Medium | Must |
| 7 | **No way to correct the order book** after a sale on the website, a split or a merger. `resume` only clears the flag, and the next check halts again. *Remedy built 2026-12-23, running from version 791ee63 on* ([progress](progress_archive.md#correcting-a-sleeves-order-book-2026-12-23-merged-with-pr-56-running-since-deployments)). **Open:** mergers, spin-offs and exchanges into another security | One stock sold by hand in an emergency: the whole sleeve stays halted | High at the first incident | A command for a stopped sleeve that accepts only what makes the sleeve's number equal the broker's | Medium | Must |
| 8 | **Whole shares don't fit** (`configs/system.yaml:24`, `engine/sizing.py:79`, `strategies/base.py:205`) | Ten names at $100 each: every stock above $100 is skipped | Certain | Fractions in backtest and paper alike; refuse stocks that Alpaca doesn't split into fractions (known in `brokers/alpaca_paper.py:256`, used nowhere) | Medium | Must |
| 9 | **Fractions are rounded to 6 digits,** sometimes up (`brokers/alpaca_paper.py:174`). Alpaca takes 9 decimals | Held 12.3456789, sent 12.3457: more than held, so the exit should be refused. Affects exits after several purchases or part fills | High with fractions | 9 decimals, rounded down, never written as `1e-05`. *Built 2026-12-23, running from version 791ee63 on.* | Small | Must |
| 10 | **Orders under $1, and tiny leftovers.** Alpaca's minimum is $1; nothing here checks it. An intraday sleeve with a leftover makes no new trades (`runner.py:830-841`) | 0.001 shares of a $200 stock block the sleeve day after day | Medium with fractions | Skip orders under $1; report leftovers under $1, but don't let them block. *Built 2026-12-23, running from version 791ee63 on.* **Open:** whether a leftover can be sold at all | Small | Must |
| 11 | **No room in the buying power.** The project's check counts purchases at their limit price (`live/risk.py`, `_exposure`), and under $2,000 Alpaca lends nothing. A larger paper account can hide this | Ten purchases of $100, limit 3% higher: $1,030 needed. The last one is refused. *Worse than written here, found 2026-12-26:* until 2026-12-26 the check also added the project's open purchases, which Alpaca, by its page on orders, has already taken off. Then only five of the ten would have gone out, and investing 95% wouldn't have helped. Corrected, running from version 5b18c82 on; seen at Alpaca on paper on 2026-12-28 ([progress](progress.md#the-first-session-with-5b18c82-2026-12-28)) | Certain for a fully invested sleeve | Invest about 95 to 97%, as the municipal sleeve does | Small | Must |
| 12 | **Order types that may not work live.** Fractions allow only orders for the day; the code can also make auction and good-till-cancelled orders (`driver.py:212, 217`). Alpaca's plan page lists auction orders as not included ([roadmap](roadmap.md)) | Every order of such a sleeve refused | Certain for such a sleeve; none is set up that way today | Refuse the setting at the start; ask Alpaca. *Built 2026-12-23, running from version 791ee63 on:* auction orders are refused at the start, good-till-cancelled ones when a fraction is sent. **Open:** the question to Alpaca, also about limit orders for fractions | Small | Must |
| 13 | **Paper fills are too good.** Alpaca's paper leaves out market impact, delay, the queue, fees and dividends (its documentation says so for fees too, but the project's accounts did book some), and it books no splits | The other way round: the champion misses about 1% a year in dividends that its replay has (a rough figure from one stored run, 2018 to 2026). A split leaves a false loss or gain ([runbook](runbook.md), "A split in a paper account"). The size traded here moves nothing. But 10 bps more a side, $1,000 bought and sold every day, is $2 a day, about $500 a year | High for frequent traders | Judge by measured spreads at 1.5 to 2 times the cost; begin with one slow sleeve; compare each fill with the quote. *Only half right, by a review of 2026-12-27:* paper fills at the quoted price, so for small orders in large stocks it is about right, or too dear if a real broker improves the price. It is too good for large orders, thin stocks and orders that wait | Small | Must |
| 14 | **Cash and blocked accounts.** Dividends, interest, deposits and withdrawals aren't booked (`reconcile.py:73, 115-123`). A block by Alpaca is only printed (`cli.py:185`), and some refusals are reported as wrong keys (`brokers/alpaca_paper.py:163-166`) | $15 of dividends a year: after about a month the warning is permanent and hides real errors. Taking out $100 might look like a loss of 10% and sell everything (not verified) | Certain over months | Read Alpaca's list of account movements every day; stop buying when blocked; show Alpaca's own words (these two: *built 2026-12-23, running from version 791ee63 on*). **Open:** the booking. Until then no transfers while a sleeve runs | Medium | Block and words: must. Booking: can wait |
| 15 | **Taxes.** No list of trades and no marks for wash sales (`tax.py` is empty). The missing *list* costs little; the tax itself is a large cost once there are gains ([figures](#what-is-certain-interest-fees-and-tax-2026-12-26)) | Little money, but tedious later | Certain | An export from the stored fills; until then Alpaca's yearly form | Medium | Can wait |
| 16 | **Paper doesn't buy what the backtest buys.** Paper adds a rebalance's purchases up while the shares being sold still count, and refuses whole orders (`live/risk.py`); the backtest checks each purchase alone and trims it (`engine/backtest.py`). Found 2026-12-23 | The champion at 3/3, counted on its holdings only: about 47% of its purchases refused, 55% invested on average against about 74% in the backtest by its usual rule, and 95% in the run that counts sales first | Certain for a sleeve that rotates its names | *Built 2026-12-23, in version 791ee63, behind a switch, off:* purchases refused only for lack of room wait until the morning's sales have filled (from 09:31, last at 09:40), each through every risk check; limits unchanged. The backtest option that counts like paper is merged, off. *Also in it, off:* challengers' replays can buy by the rule of the champion's sleeve, and the demotion reference can be pinned to one run (SPEC §8.3). The one reference run was made on 2026-12-24 (`2026-12-24-demotion-reference`): its floor is 2.6 to 4.9 points lower, so a demotion by it is less likely. All three options would come together; planned for 2027-01-16, **decided against on 2026-12-28**, so they stay off: 2 of 8 sales were complete by 09:35, 7 were needed ([outcome](progress.md#purchases-that-wait-for-the-mornings-sales-2026-12-23-merged-with-pr-65-off-running-since-deployments)). The gap stays open: 39.8% invested on average in the first eight sessions. *2026-12-29:* a new condition for the first of the three alone, with no limit or floor loosened, is read once on 2027-02-10 (same section). Still open, and a person's decision: letting paper count sales before they fill, which can exceed 1x | Medium | Must: until then the paper results don't test the backtested strategy |

**Found later (2026-12-26):** the gross limit counts held shares at the last close, so after a strong rise overnight one purchase too many can go out ([roadmap](roadmap.md#needs-a-human-decision)).

## Account rules at Alpaca (read 2026-12-23)

- **Margin accounts only.** Alpaca offers [no cash accounts](https://alpaca.markets/support/alpaca-cash-accounts). Under $2,000 it is a "limited margin" account that may trade with money not yet settled. So the tracking of settled cash in SPEC 12.5 looks unnecessary there (a judgement).
- **Under $2,000:** [no borrowed money and no short sales](https://docs.alpaca.markets/docs/margin-and-short-selling). Above it, the same page (read again 2026-12-25) names no borrow fee for shares that are easy to borrow; others must be reserved first, for a fee. The project doesn't sell short ([why](ideas_dropped.md#looked-at-and-dropped-without-a-test-2026-12-22), "Shorting on bad news").
- **Day trades:** the old rule (four day trades, $25,000) is gone, at [FINRA](https://www.finra.org/rules-guidance/notices/26-10) and [at Alpaca](https://alpaca.markets/blog/finra-retires-the-pdt-rule-introducing-alpacas-new-intraday-margin-framework/), also for [accounts without borrowing](https://docs.alpaca.markets/us/docs/intraday-margin-rule-for-non-leverage-margin-accounts).
- **Fractions:** [orders for the day only](https://docs.alpaca.markets/docs/fractional-trading), from $1, up to 9 decimals. The guide lists market, limit, stop and stop-limit orders; the [API reference](https://docs.alpaca.markets/reference/postorder) says market orders only. A stop on a fraction must be renewed every day.
- **Fees:** small. The [fee schedule](https://files.alpaca.markets/disclosures/library/BrokFeeSched.pdf) has the SEC fee at $20.60 per $1 million sold, the audit-trail fee at $0.000003 a share, and FINRA's trading fee at $0. Each is added up per day and rounded up to a cent: with $1,000 sold every day about 4 cents a day, $10 a year; with less than $485 sold a day 2 cents. A voluntary corporate action costs $100, a tenth of the account: never choose one.
- **Company events:** a new security number makes [the old symbol inactive](https://docs.alpaca.markets/us/docs/mandatory-corporate-actions). The project's risk check then refuses the exit (`risk.py:74`).
- **Paper trading:** [what it leaves out](https://docs.alpaca.markets/docs/paper-trading).

## What is certain: interest, fees and tax (2026-12-26)

**General arithmetic for US federal tax, not tax advice. Ask a tax professional before using real money.** The tax rate that would apply isn't known here and isn't guessed, so the table shows several. State tax is missing, except in one example row. Rates and fees are those of December 2026 and will change. No return was computed on the project's data.

**In short**
- **Tax is a large cost as soon as there is a gain,** and for a rule that trades little the largest. (For one that trades everything every day, spreads can cost more.) At income rates of 12 to 24% a rule that is always invested and sells within a year must earn about 1 to 1.5 points a year more than SPY, before tax, only to leave as much as SPY held for ten years, if SPY makes 7 to 9%. At higher rates it is 2.2 to 3.6 points.
- **Interest on idle cash is the only nearly sure extra income worth naming,** and only for an eligible account that has signed up. The rate can change any day, and the interest is taxed as income.
- **Fees are small,** except for an account of $1,000 that trades everything every day.

### What tax takes from short holds
SPY is held for ten years and sold at the end; its dividends (1.2% a year) are taxed every year at the long-term rate, and the rest is reinvested. The short rule is always invested and pays the income rate on its whole gain every year. All in % a year, after costs, before tax.

| Tax rate: income / long-term | SPY at 7%: the rule must earn | Extra | SPY at 9%: the rule must earn | Extra |
|---|---|---|---|---|
| 0% / 0%, or a Roth retirement account | 7.0 | 0 | 9.0 | 0 |
| 12% / 0% | 8.0 | **1.0** | 10.2 | **1.2** |
| 22% / 15% | 7.9 | **0.9** | 10.2 | **1.2** |
| 24% / 15% | 8.1 | **1.1** | 10.5 | **1.5** |
| 32% / 15%, plus the 3.8% on investment income | 9.2 | **2.2** | 12.0 | **3.0** |
| 35% / 15%, plus the 3.8% | 9.7 | **2.7** | 12.6 | **3.6** |
| 37% / 20%, plus the 3.8% | 9.5 | **2.5** | 12.4 | **3.4** |
| *Example with a state:* 22% / 15%, plus 5% on both | 8.0 | **1.0** | 10.4 | **1.4** |

- **Which rates belong together** (IRS: [income rates for 2026](https://www.irs.gov/newsroom/irs-releases-tax-inflation-adjustments-for-tax-year-2026-including-amendments-from-the-one-big-beautiful-bill), [the 3.8%](https://www.irs.gov/taxtopics/tc559)). The 3.8% starts at an income of $200,000 for a single person and $250,000 for a couple. So it falls on the whole 32% bracket and on part of the 24% bracket (then the extra there is 1.2 and 1.7). The 0% for long holds ends at about the same income as the 12% bracket. A large gain sold in one year can lift part of itself into the next rate, with SPY too.
- **One line counts for gains in shares and most funds: more than one year** ([IRS](https://www.irs.gov/taxtopics/tc409)). An hour, three days and eleven months are taxed alike. A rule that holds just over a year needs only 0.2 to 0.4 points at 22% / 15%.
- *Exceptions ([IRS](https://www.irs.gov/publications/p550)):* options on a broad index (such as SPX or XSP, not SPY) count as 60% long-term however short the hold, and are taxed at each year's end even if unsold. Funds that hold gold or silver itself are usually taxed as collectibles: up to 28% even after a year (from memory, so check it). The lower rate on dividends needs more than 60 days of holding around the ex-date.
- **A rule that only equals SPY before tax loses to it.** $10,000 at 7% become about $17,000 in ten years with 22% taken every year, about $18,200 with SPY held (15% at the end), and $19,700 without tax.
- **Losses** reduce other gains. Beyond that at most $3,000 a year count against other income ($1,500 if married and filing separately); the rest waits for later years. So tax makes the swings smaller too, as far as the losses can be used. The table assumes no losing year. If a loss has to wait, the rule needs more than it shows.
- **Tax may be due during the year:** a gain can require [estimated payments](https://www.irs.gov/taxtopics/tc409) before the yearly return.
- **Wash sales:** if the same security, or one that is "substantially identical", is bought within 30 days before or after a sale at a loss, the loss is postponed, not lost. Rules that buy the same names again and again do this constantly. It counts across all one's accounts, and a spouse's purchase counts too. If the purchase is in one's own retirement account, the loss is [gone for good](https://www.irs.gov/irb/2008-03_IRB).
- **A retirement account** has no yearly tax. From a Traditional one, withdrawals are normally taxed as income; from a Roth, qualified ones are free. Alpaca offers [Traditional and Roth accounts](https://alpaca.markets/blog/alpaca-introduces-individual-retirement-accounts-for-trading-api-users/) to API users who are US tax residents. Paying in is limited ([$7,500 for 2026](https://www.irs.gov/newsroom/401k-limit-increases-to-24500-for-2026-ira-limit-increases-to-7500), all such accounts together, a little more from age 50), needs [earned income](https://www.irs.gov/retirement-plans/plan-participant-employee/retirement-topics-ira-contribution-limits), and for a Roth ends at [high incomes](https://www.irs.gov/newsroom/401k-limit-increases-to-24500-for-2026-ira-limit-increases-to-7500). Taking out early can cost tax and a penalty, and losses there can't be set against other gains. Whether it fits is a personal decision, with a professional.
- *Simplified:* one steady return, one rate for all gains, every loss used at once. The 7 and 9% are assumptions, not forecasts. With five years the extra is up to 0.4 points smaller, with twenty up to 0.6 larger.

### What is sure, in dollars a year
Before tax, if the rates stay for a year. The lines belong to different sleeves, so they don't add up.

| What | $1,000 | $5,000 | $10,000 | Sure? |
|---|---|---|---|---|
| Interest at 3.82% on idle cash, champion with 30% idle (backtest) | $11 | $57 | $115 | If the account is eligible, after signing up |
| The same with 45% idle (paper's purchase rule, counted on a backtest's holdings; in the first eight sessions about 60% was idle) | $17 | $86 | $172 | The same |
| The same for the municipal sleeve, idle 96% of the year | $37 | $184 | $368 | The same |
| Lending out shares | $0 | $0 | $0 | Don't count on it |
| *Avoided:* the paid data plan, $99 a month | $1,188 | $1,188 | $1,188 | If it isn't bought |

- **Interest:** Alpaca's [cash programme](https://alpaca.markets/blog/alpaca-launches-high-yield-cash-program-for-trading-api-users-enabling-growth-on-deposits/) pays "up to 3.82%" since 2026-12-11. It isn't a gain over SPY; it only makes waiting cheaper. A bill fund pays about 0.2 points more (search extract), so one round trip takes about 17 days to earn back: too long for holds of three sessions.
- **Two questions for Alpaca, before real money:**
  1. The page offers the programme only to users "classified as non-pattern day traders", a class that is being abolished. Does it cover an account that trades every day?
  2. Does money from a sale earn interest before it is settled? The opening-range sleeve is in cash every night, but often unsettled, so it isn't in the table.
- **Lending:** [no promise](https://docs.alpaca.markets/us/docs/fully-paid-securities-lending) that anything is lent, no broker insurance (SIPC) for lent shares, and the payments that replace dividends may be taxed higher.
- **Data:** the full plan would take 119, 24 or 12% of such an account a year. The free plan is enough at this size (a judgement).

**Fees in a year from 2027** (none for the order itself). Each kind of fee is added up per day and [rounded up to a cent](https://files.alpaca.markets/disclosures/library/BrokFeeSched.pdf) (schedule of 2026-12-11). FINRA's fee, $0 until the end of 2026, [comes back](https://www.finra.org/sites/default/files/2026-09/SR-FINRA-2026-021.pdf) at $0.000195 a share sold and is included. Shares at $150; much cheaper shares can cost a little more. Spreads come on top and are larger.

| Trading | $1,000 | $5,000 | $10,000 |
|---|---|---|---|
| 60% of the account every third session | $3 (0.34%) | $8 (0.15%) | $13 (0.13%) |
| 60% once a week | $2 (0.20%) | $5 (0.09%) | $8 (0.08%) |
| The whole account every day | **$13 (1.26%)** | $33 (0.66%) | $60 (0.60%) |

What could follow from this: [proposals in the roadmap](roadmap.md#needs-a-human-decision); nothing is changed.

## Already well covered: don't build it again

- One id per decision, no double sending, orders without an answer, recovery after a crash.
- Part fills in the order book; a cancel is confirmed before a new exit.
- Positions and orders compared with the broker, with an allowance for fees on sales.
- Price collar, nothing borrowed, no short sales, checks for old data and a wrong clock.
- Positions held over a close are sold at the next open. Missed jobs raise alerts; a critical alert that didn't arrive is sent again.
- Two separate keys for live trading, and paper refuses live settings.
- Encrypted backups: the program is built, but off until a folder and a password are set. **Until then there is no backup outside this computer** ([set-up](runbook.md#set-up-the-backup)).
- Two sleeves on one account are refused (`walkforward/config.py:702-704`), because each would take the other's positions for a mismatch. With $1,000, run one sleeve.

**The emergency stop** sells nothing and needs a running runner. `paper flatten` sells, with limit orders that aren't given a new price. In a real emergency: `flatten`, then look at Alpaca's app. Details: [runbook](runbook.md).

## Not verified

- How fast Alpaca changes the number of shares on a split's first day, and how it pays for fractions.
- Whether the equity of the last close, the basis of the loss limit, changes with deposits and withdrawals.
- Whether a leftover under $1 can be sold with an order.
- Whether Alpaca takes limit and stop orders for fractions: its pages contradict each other.
- Whether this account may send auction orders. The [page on orders](https://docs.alpaca.markets/docs/orders-at-alpaca) marks them "Yes*": ask the sales team. With fractions they are not possible.
- FINRA's trading fee may come back on 2027-01-01 (one page of another broker). *Confirmed on 2026-12-26:* it does, by [FINRA's own filing](https://www.finra.org/sites/default/files/2026-09/SR-FINRA-2026-021.pdf).

What to do in which order: [`ideas_engineering.md`](ideas_engineering.md#before-the-first-real-1000-review-of-2026-12-23), "Before the first real $1,000".
