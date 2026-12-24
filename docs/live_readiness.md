# What is missing before a first live account of about $1,000

A review of 2026-12-23, by reading the code (commit b7b2e89) and Alpaca's public pages. Nothing was run for it, and no account was asked. Live trading stays off; the rules for switching it on are in [`SPEC.md`](SPEC.md), section 12.

**Verdict: not ready.** The order book and the recovery after a crash look solid in the code. Missing are mainly: what happens to open positions when something stops, sizes and limits that fit $1,000, and company events such as splits.

**Judgement, not measurement:** how likely a gap is, its size of work, the order of the table, "must" or "can wait", and the losses in the examples. File and line refer to b7b2e89, under `walkforward/live/` unless noted.

## Gaps, largest possible loss first

| # | What happens | Example at $1,000 | Likely? | Simplest remedy | Work | When |
|---|---|---|---|---|---|---|
| 1 | **Computer or runner off: nothing sells.** The opening-range sleeve's stop is an order for one day; the other sleeves have none at the broker. No stop button on the phone (SPEC 12.6) | Fully invested, the market falls 8%: -$80. One 10% position that halves: -$50 | High over a year on a home computer | A computer that is always on, an outside check that alerts the phone, a page on closing by hand in Alpaca's app; then day stops, renewed each morning | Large | Must |
| 2 | **A halt cancelled protective stops** and ended the loss check and the exit before the close (`runner.py:247, 370, 805-811`). *Remedy built 2026-12-23, not deployed* ([progress](progress.md)) | A mismatch at 11:00, $1,000 held overnight without a stop, a gap of 5%: -$50 | Medium | A halt keeps orders that only close a position, and goes on protecting. An unfinished loss exit goes on the next day | Medium | Must |
| 3 | **The daily loss limit hardly covered daily sleeves:** checked at 09:20 and 09:45 only, against the last close (`runner.py:736, 776, 990`). *Remedy built 2026-12-23, not deployed.* **Open:** a limit on the loss since the account's high; its number is the owner's decision | $1,000 at 09:45, $900 at the close: a 5% limit never trips, that day or the next | Certain on such a day | Check at every reconciliation, with a second look before it sells | Small | Must |
| 4 | **Splits, mergers, new symbols.** An exit takes its shares from the broker (`runner.py:700-705, 938`). If that is still the old number after a reverse split, it sells too many | 20 shares at $5; after 1:10 it should be 2 at $50. Selling 20 is a sale of $1,000, 18 shares too many. Alpaca may refuse it; don't rely on that | Rare per stock, near certain over years | *Partly built 2026-12-23, not deployed:* a check at 09:20, and one for `flatten`, the loss limit and shares held over a night. **Open:** no answer from Alpaca (the exits go out, with a warning), mergers, spin-offs; for the second check also the days after a split's first, and new symbols | Medium | Must |
| 5 | **The live limits don't exist.** The approved amount of money is stored but used nowhere (`approval.py:29`). Weekly loss, orders a day and automatic cuts (SPEC 12.4) are missing, and so is the connection to a live account | $1,000 approved, $5,000 in the account: a 10% position is $500, not $100 | High once more money is paid in | Size from the smaller of the two; add the limits. The numbers are the owner's | Medium | Must |
| 6 | **Exits that don't fill wait a day.** Unfilled daily orders are cancelled at 09:45, exits too (`runner.py:760-771`). A refused exit is only a warning (`:448-452`) | A $100 position opens 5% lower, below the 3% limit, and is held another session. Another -10%: about -$10 | Medium, and in falling markets | Give exits a new price once or twice after 09:45; make a refused exit a critical alert | Medium | Must |
| 7 | **No way to correct the order book** after a sale on the website, a split or a merger. `resume` only clears the flag, and the next check halts again. *Remedy built 2026-12-23, not deployed* ([progress](progress.md)). **Open:** mergers, spin-offs and exchanges into another security | One stock sold by hand in an emergency: the whole sleeve stays halted | High at the first incident | A command for a stopped sleeve that accepts only what makes our number equal the broker's | Medium | Must |
| 8 | **Whole shares don't fit** (`configs/system.yaml:24`, `engine/sizing.py:79`, `strategies/base.py:205`) | Ten names at $100 each: every stock above $100 is skipped | Certain | Fractions in backtest and paper alike; refuse stocks that Alpaca doesn't split into fractions (known in `brokers/alpaca_paper.py:256`, used nowhere) | Medium | Must |
| 9 | **Fractions are rounded to 6 digits,** sometimes up (`brokers/alpaca_paper.py:174`). Alpaca takes 9 decimals | Held 12.3456789, sent 12.3457: more than held, so the exit should be refused. Affects exits after several purchases or part fills | High with fractions | 9 decimals, rounded down, never written as `1e-05`. *Built 2026-12-23, not deployed.* | Small | Must |
| 10 | **Orders under $1, and tiny leftovers.** Alpaca's minimum is $1; nothing here checks it. An intraday sleeve with a leftover makes no new trades (`runner.py:830-841`) | 0.001 shares of a $200 stock block the sleeve day after day | Medium with fractions | Skip orders under $1; report leftovers under $1, but don't let them block. *Built 2026-12-23, not deployed.* **Open:** whether a leftover can be sold at all | Small | Must |
| 11 | **No room in the buying power.** Our check counts purchases at their limit price (`risk.py:108, 141`), and under $2,000 Alpaca lends nothing. A larger paper account can hide this | Ten purchases of $100, limit 3% higher: $1,030 needed. The last one is refused | Certain for a fully invested sleeve | Invest about 95 to 97%, as the municipal sleeve does | Small | Must |
| 12 | **Order types that may not work live.** Fractions allow only orders for the day; the code can also make auction and good-till-cancelled orders (`driver.py:212, 217`). Alpaca's plan page lists auction orders as not included ([roadmap](roadmap.md)) | Every order of such a sleeve refused | Certain for such a sleeve; none is set up that way today | Refuse the setting at the start; ask Alpaca. *Built 2026-12-23, not deployed:* auction orders are refused at the start, good-till-cancelled ones when a fraction is sent. **Open:** the question to Alpaca, also about limit orders for fractions | Small | Must |
| 13 | **Paper fills are too good.** Alpaca's paper leaves out market impact, delay, the queue, fees and dividends | Our size moves nothing. But 10 bps more a side, $1,000 bought and sold every day, is $2 a day, about $500 a year | High for frequent traders | Judge by measured spreads at 1.5 to 2 times the cost; begin with one slow sleeve; compare each fill with the quote | Small | Must |
| 14 | **Cash and blocked accounts.** Dividends, interest, deposits and withdrawals aren't booked (`reconcile.py:73, 115-123`). A block by Alpaca is only printed (`cli.py:185`), and some refusals are reported as wrong keys (`brokers/alpaca_paper.py:163-166`) | $15 of dividends a year: after about a month the warning is permanent and hides real errors. Taking out $100 might look like a loss of 10% and sell everything (not verified) | Certain over months | Read Alpaca's list of account movements every day; stop buying when blocked; show Alpaca's own words (these two: *built 2026-12-23, not deployed*). **Open:** the booking. Until then no transfers while a sleeve runs | Medium | Block and words: must. Booking: can wait |
| 15 | **Taxes.** No list of trades and no marks for wash sales (`tax.py` is empty) | Little money, but tedious later | Certain | An export from the stored fills; until then Alpaca's yearly form | Medium | Can wait |
| 16 | **Paper doesn't buy what the backtest buys.** Paper adds a rebalance's purchases up while the shares being sold still count, and refuses whole orders (`live/risk.py`); the backtest checks each purchase alone and trims it (`engine/backtest.py`). Found 2026-12-23 | The champion at 3/3, counted on its holdings only: about 47% of its purchases refused, 55% invested on average against about 74% in the backtest | Certain for a sleeve that rotates its names | One rule for both. An option that makes the backtest count like paper is built, but off (2026-12-23); loosening paper's check is the owner's decision | Medium | Must: until then the paper results don't test the backtested strategy |

## Account rules at Alpaca (read 2026-12-23)

- **Margin accounts only.** Alpaca offers [no cash accounts](https://alpaca.markets/support/alpaca-cash-accounts). Under $2,000 it is a "limited margin" account that may trade with money not yet settled. So the tracking of settled cash in SPEC 12.5 looks unnecessary there (a judgement).
- **Under $2,000:** [no borrowed money and no short sales](https://docs.alpaca.markets/docs/margin-and-short-selling).
- **Day trades:** the old rule (four day trades, $25,000) is gone, at [FINRA](https://www.finra.org/rules-guidance/notices/26-10) and [at Alpaca](https://alpaca.markets/blog/finra-retires-the-pdt-rule-introducing-alpacas-new-intraday-margin-framework/), also for [accounts without borrowing](https://docs.alpaca.markets/us/docs/intraday-margin-rule-for-non-leverage-margin-accounts).
- **Fractions:** [orders for the day only](https://docs.alpaca.markets/docs/fractional-trading), from $1, up to 9 decimals. The guide lists market, limit, stop and stop-limit orders; the [API reference](https://docs.alpaca.markets/reference/postorder) says market orders only. A stop on a fraction must be renewed every day.
- **Fees:** small. The [fee schedule](https://files.alpaca.markets/disclosures/library/BrokFeeSched.pdf) has the SEC fee at $20.60 per $1 million sold, the audit-trail fee at $0.000003 a share, and FINRA's trading fee at $0. Each is added up per day and rounded up to a cent: with $1,000 sold every day about 4 cents a day, $10 a year; with less than $485 sold a day 2 cents. A voluntary corporate action costs $100, a tenth of the account: never choose one.
- **Company events:** a new security number makes [the old symbol inactive](https://docs.alpaca.markets/us/docs/mandatory-corporate-actions). Our risk check then refuses the exit (`risk.py:74`).
- **Paper trading:** [what it leaves out](https://docs.alpaca.markets/docs/paper-trading).

## Already well covered: don't build it again

- One id per decision, no double sending, orders without an answer, recovery after a crash.
- Part fills in the order book; a cancel is confirmed before a new exit.
- Positions and orders compared with the broker, with an allowance for fees on sales.
- Price collar, nothing borrowed, no short sales, checks for old data and a wrong clock.
- Positions held over a close are sold at the next open. Missed jobs raise alerts; a critical alert that didn't arrive is sent again.
- Two separate keys for live trading, and paper refuses live settings.
- Encrypted backups: built, off until a folder and a password are set.
- Two sleeves on one account are refused (`walkforward/config.py:702-704`), rightly: each would take the other's positions for a mismatch. With $1,000, run one sleeve.

**The emergency stop** sells nothing and needs a running runner. `paper flatten` sells, with limit orders that aren't given a new price. In a real emergency: `flatten`, then look at Alpaca's app. Details: [runbook](runbook.md).

## Not verified

- How fast Alpaca changes the number of shares on a split's first day, and how it pays for fractions.
- Whether the equity of the last close, the basis of the loss limit, changes with deposits and withdrawals.
- Whether a leftover under $1 can be sold with an order.
- Whether Alpaca takes limit and stop orders for fractions: its pages contradict each other.
- Whether this account may send auction orders. The [page on orders](https://docs.alpaca.markets/docs/orders-at-alpaca) marks them "Yes*": ask the sales team. With fractions they are not possible.
- FINRA's trading fee may come back on 2027-01-01 (one page of another broker).

What to do in which order: [`ideas_backlog.md`](ideas_backlog.md), "Before the first real $1,000".
