# 2026-12-22: can cheaper trading rescue an effect that costs destroyed?

**Desk study: no new return computed, no trials.** Every figure about our rules comes from the published entries of this journal, or is plain arithmetic on them (marked *derived*). Nothing was run on prices.

**Answer: no, and no new test is proposed.** Few of the gross effects survive a correction for some 250 rules tried. None of the well-measured ones clears t 2.5 at a cost we can expect to get.
The one still open, insider purchases from open to close, already has a registered test at real prices.

**Found on the way, and it matters for other studies:** Alpaca's plan page says opening- and closing-auction orders are *not included* in the commission-free account. They come with a plan that asks for a $30,000 deposit and a commission. Fractional shares can't use them on either plan.
So "trade it in the auction" is probably not open to a $1,000 account (not confirmed with Alpaca).

**Note of 2026-12-31:** the t of 15.5 in the first row below was measured with prices carried forward. Scored between real trades it is 8.7, or 7.5 with Newey-West errors, so "yes, as a ranking" stands ([audit](2026-12-31-audit-15-minute-ranking.md)).

## 1. The effects

**The bar.** The best of 250 useless rules is expected to show a t of about 2.8. A plain (Bonferroni) correction at 5% asks for 3.5 in one direction, 3.7 in both. It is a little too strict because our rules resemble each other, and too lenient because more was tried than 250 rules.

"Cost to pass" is the largest round trip at which the mean would still have t 2.5, *derived* from the published mean and t, with the noise unchanged. "None" means that free trading would not be enough.

| Effect (entry) | Gross a trade | t | Sample, trades a year | Cost, round trip | Cost to pass | Later years | Survives 250? |
|---|---|---|---|---|---|---|---|
| 15-minute model's ranking (`cost-edge`) | +3.7 bps at a 2 bps bar, +10.7 at 4 | 15.5, of the *ranking* | 2021-26; 3,900 / 300 | 8 assumed | no t in money published; Sharpe 0.72 at 2 bps, SPY 0.80 | not published | **yes, as a ranking** |
| 30-minute model's ranking (`cost-edge`, `passive-orders`) | +8.1 | 7.6 ranking, **1.7 money** | 2021-26; 500 | 9.8 measured | none | 2025 loses | yes as a ranking, no as money |
| Ranker on 15 funds (`etf-intraday`) | under 1 in the best tenth | 9.9 ranking | 2021-26 | 4 | under 1 | not published | yes, but worth nothing |
| Insider purchases, open to close (`insider-purchases`) | +27.3 over SPY | 5.88 | 2016-26; about 410 | 17.6 to 48 | about 16 | positive in all 11 years | **yes,** but found by looking, against a loose control |
| Insider purchases, one session (same) | +12.5 | 3.45 | 2016-26; 600 | 17.8 | about 3 | not published | just misses |
| Strong nights (`overnight-persistence`) | +10.5, of which 4.8 beyond the average stock | 4.14 ranking, 3.19, **2.17** | 2018-26; 2,500 | 8 assumed | none | 2020 and 2026 carry it; +2.2 (t 1.03) without them | ranking yes, money no |
| Yesterday's weakest funds (`yesterdays-losers`) | +10.2% a year, about 5 bps | 3.25 | 2006-26; 590 | 5 measured | 1.2 | see the next row | no, but repeated: nine sectors 1999-2006 t 2.95, countries 2.78 |
| The same, opening auction (`losers-in-the-auction`) | +13.8% a year | 3.07 | 2018-26; 590 | 4.6, formula | 1.3 | **faded: t 1.33 since June 2022** | no |
| Champion's picks (`small-cap-reversal`) | +22 in three sessions beyond the average stock | 2.75 | 2018-26 | 18 charged at the close | 2 | not published; at zero cost Sharpe 0.89, SPY 0.85 | no |
| Hedged skew (`options-second-batch`) | $6.93; $1.20 without interest | 3.74; **1.93** | 2008-25; 240 | $11.97 | none without interest | t 0.76 since 2020 | no, for our kind of account |
| Put spread, 30 days (`options-strategies`) | about $4 beyond SPY | 2.87 | 2008-25; 240 | $7.96 | under $1 | **gone since 2014** (t -0.01, 0.37) | no |
| Weekend put spread (`options-third-batch`) | $3.06 | 2.60 | 2008-25; 50 | $6.39 | $0.12 | held to expiry: nothing | no |
| Gold at night (`ten-odd-ideas`) | +6.0% a year since 2016, 2.4 bps | about 2.7, *derived* | 2004-26; 250 | 4 assumed | 0.2 | better later (about 1.2 before 2016) | no |
| Night before settlement (`expiry-morning`) | +13.2 | 2.7, *derived* | 2003-26; 12 | 2 assumed | 0.9 | **gone since 2022** (-1.4) | no |
| Municipal funds at New Year (`forced-sellers`) | +192 beyond MUB | 2.8, *derived* | 2007-26; 1 | 40 assumed, 15 measured at the close | 18 | t 1.43 since 2020; not significant net of leverage | no; on paper already |

**Positive before costs, but under t 2.5** (not worth rescuing: free trading would not make them significant): weak nights bought for the day +3.9 bps (t about 1), weakest funds to 10:00 +2.2 (1.50), a bitcoin ETF at night +14.5 (2.0, *derived*), sharp falls without a filing +14.8 (1.39),
lagging small caps +17.8 (1.06), before the dividend +6.8, bitcoin falls into an inverse fund +2.2, filings by noon +0.9 (0.21), calm put spread (2.44), calm condor (2.30), insider purchases over five sessions +3.7 (1.14).

**High t values that costs did not decide:** Canada at month end (4.09, already after costs), municipal trend since 2016 (3.85, after costs, absent before), junk bond trend (3.90 before 2016, -0.10 since), calendar effects abroad (3.29, 1.27 since 2007), Nasdaq breakouts
(2.53 to 3.72 after costs, then -2.73 on two other funds), US month end (3.51, 1.77 since 2016). They failed on time or on other markets.

**What survives the correction:** the models' rankings, the overnight ranking, and insider purchases from the open. **Only the last one is measured in money.** The weakest funds don't pass, but they are the only effect repeated on unseen data, so they are worked out below as well.

## 2. What cheaper trading would cost

### Passive orders are not a discount

Our own measurement (`passive-orders`, 2,477 signals at real quotes) is the best evidence we have:
- 85% of the orders waiting at the bid filled. The filled ones then moved **+0.8 bps, the missed ones +50.7**.
- The entry's half-spread was 4.6 bps on average. Waiting gained 1.8 bps a signal over market orders (SE 2.0), 0.6 without one trading halt. So **only 13% to 40% of the half-spread was kept**, and even that isn't distinguishable from zero.
- Free fills at the midpoint, which nobody gets, gave a Sharpe of 0.75 against SPY's 0.80.

The literature agrees in direction (read only as search summaries): unfilled limit orders cost money because the price has left, and filled ones suffer from adverse selection.

### Market orders are cheaper than the quote, by an unknown amount

A retail market order usually goes to a wholesaler, who improves the price. Dyhrberg, Shkilko and Werner (2023) find an average improvement of 24% of the quoted spread, and 44% in S&P 500 stocks. That leaves 52% or 12% of the half-spread to pay. **Nobody has measured this for Alpaca here**, and it is for all
hours, not the first minute, and not for funds. Below, 24% is the "fair" case and 44% the "best" one. Add one cent a sale.

### The four candidates (*derived*)

| | Gross | Needed for t 2.5 | Ordinary market order, fair / best | Passive | Auction (needs $30,000) | Verdict |
|---|---|---|---|---|---|---|
| **Insider, open to close** | 27.3 bps | about 16 round trip | not known: spreads of these stocks just after the open are unmeasured; the general cost tables say 7 to 22 (top tier) and about 46 ($50-100M a day), depending on the table and the time of day | the gain is a rise straight after the open, so missed orders are probably the winners | 12 to 18 by the table, unmeasured | **open; its test is registered** |
| **Weakest funds** | 13.8% a year | 0.65 bps a side | 1.5 / 0.5 bps a side: leaves +8.1% (t 1.8) / +12.0% (2.7); **since June 2022 +2.3% (0.4) / +6.2% (1.0)** | saves 0.3 to 1.0 of 2.5 bps: not enough | $30,000: about 9 bps a side by formula, or over 33% a year; $100,000: about 16 | no |
| **30-minute model** | 8.1 bps | can't be reached | 5.6 / 2.1 round trip: leaves +2.5 / +6.0 (t 0.5 / 1.2) | measured: +0.1 | decides during the day | no |
| **Strong nights** | 4.8 bps beyond the average stock | can't be reached | about 6 / 2 round trip (15:57 and 09:31): leaves -1.5 / +2.6 (t 1.2 at best) | not measured; would probably miss the names that rise | about 5 round trip at $30,000: nothing left | no |

- **The funds are caught between two limits.** Small enough for their opening auctions (median $2.1 million) means an account too small to be allowed in. At $30,000 an order is $10,000, half a percent of the auction. The charge is a formula, not a measurement; but at a quarter of it 8% a year would still go.
  Even free trading gives only t 1.33 since June 2022.
- **The 15-minute model** needs about 2 bps a round trip for a Sharpe that is still below SPY's. Its 3,900 trades a year also exceed what a cash account can do (ten 10% purchases a day).

### The other ways out

- **Fewer, larger trades:** there is no fixed fee to spread, except the cent a sale. Spreads are proportional, impact grows with size, and fewer names mean more noise.
- **Only the narrowest spreads:** the effects are smallest there. The ranker earns under 1 bp on the cheap funds. The nine large sector funds (1.0 to 1.8 bps a side) have t 1.34 since 2016 (`yesterdays-losers`); an earlier audit recomputed 1.50, with a script that is not in the repo. Picking the cheap names now would also be a choice made after seeing results.
- **Holding longer, overlapping entries:** tried five times, and the edge faded at least as fast as the cost. Staggered reversal 0.45 against 0.67 (its daily picks trade more, not less); strong nights kept through the day +2.0 bps (t 0.65); hedged skew to expiry nothing; weekend spread to expiry nothing; the model's ranking halves at 60 minutes and is gone by the close.
- **Netting against another sleeve:** it needs a sleeve that trades the same names the opposite way at the same time, for its own good reasons. We have none, and no winner to attach a tie-breaker to.

**Why it keeps ending here (our reading, not a measurement):** the short-term price effects are mostly payment for providing liquidity (buying what others dump). The spread is the price of the same service, so an effect about as large as the spread is what one should expect to find, and not to keep.

## 3. What Alpaca offers (public pages, read 2026-12-22)

| | Rule |
|---|---|
| Opening auction (`opg`) | Market or limit, sent between 19:00 the evening before and **09:28**. Goes to the listing exchange. Unfilled: cancelled |
| Closing auction (`cls`) | The same until **15:50** |
| Who may use them | The plan page lists market- and limit-on-open and on-close as **"not included" in the commission-free plan**, included in "Smart Router": $30,000 net deposit, $0.0040 a share all-in (0.4 bps a side at $100) or tiered. The order documentation names no plan, but marks both "Yes*": contact the sales team |
| Fractional and dollar orders | From $1; market, limit, stop; **day orders only: no `opg`, no `cls`.** Dealt with Alpaca as principal; expected price: the quote when the order arrives |
| Limit prices | Whole cents from $1 up, so no midpoint price when the spread is one cent |
| Midpoint peg | "Coming soon", Smart Router only |
| Choosing the exchange | Smart Router only (NYSE, Nasdaq, Arca), day orders |

**Paper against live, for orders that wait:**
- Paper fills a waiting limit only once the other side's quote reaches it. It ignores the queue, our size against the quote, impact and price improvement, and fills 10% of orders in random parts. So it is too strict when a price only touches the limit, too generous on size, and says nothing about what waiting really earns.
- Paper never enters an auction: per Alpaca's forum staff it simulates `opg` orders as market orders at the opening quote, while live ones get the listing exchange's auction price (a customer's two live one-share fills matched it).
  On 2026-12-17 our paper account let 8 of 10 limit-on-open orders expire, six of them inside their limits. That says nothing about live auctions, good or bad.
- Paper accepted our `opg` orders without any plan. **So a paper success would not show that the live account may send them.**

## 4. Conclusion

**No proposal.** The line "a cheaper way to trade will rescue one of the finished studies" is closed. This doesn't close costs as a subject, nor any category of ideas.

- **Why not a forward test of the weakest funds,** the best repeated effect? Its yearly noise is about 12%. If the best-case +6.2% a year since June 2022 is true, t 2.5 with 80% power takes about **40 years**; at the fair-case +2.3%, 300. Its shadow without orders is deployed since 2026-12-22 (first session 2026-12-24); nothing should be added.
- **Why not insider purchases?** The registered study (`insider-same-day`) is this very question on real auction prices and quotes, with matched controls and a second sample. Changing it now would spoil it. **But its way A (opening auction) can't be traded by a commission-free account,** and the sale in the closing auction
  that A and B share can't either: it would have to be a market order just before the close. Only B fits $1,000. This belongs in the reading of its result, not in its rules.
- **What would reopen the question:** for insider purchases, and perhaps the 15-minute model, measured price improvement of our own small live orders clearly better than 44% of the spread at the open. For the 30-minute model and strong nights even free trading would not be enough, and the weakest funds have faded since 2022; or a passing strategy whose orders another signal could steer at no extra cost.

**For new ideas:** ask for a gross edge of at least three times the round trip *before* running (a rule of thumb; `lead-lag` reported it). In the table only the yearly municipal trade and the settlement night had that, and the second is gone since 2022.

## What could be wrong

- "Cost to pass" assumes that the noise stays the same and that the published t belongs to the published mean. For insider purchases the t is by day and the mean by event, so 16 bps is rough.
- The best and fair cases borrow an average from other brokers' customers. If Alpaca's fills after the open are worse than quoted, everything here looks better than it is.
- For the funds, the auction price stands in for the midpoint just after the open; for the 16 funds together that was not tested.
- Adverse selection was measured on one model's volatile stocks and carried over to the funds. A reversal may suffer less, or more.
- Several t values are for a ranking, not for money; a ranking can be certain and worthless.
- Trades a year of the weakest funds: 590 round trips in single funds. `yesterdays-losers` says "nearly 400", which counts one-way trades in units of the whole account: 392 / 2 x 3 funds = 588, the same.
- Not verified: whether the commission-free live account really rejects `opg` and `cls` orders (the plan page says so, the order documentation only says to contact sales; ask the broker), what Alpaca passes on of exchange fees, and any live fill of ours, as there are none.

## Sources

Alpaca: [orders](https://docs.alpaca.markets/docs/orders-at-alpaca), [fractional trading](https://docs.alpaca.markets/docs/fractional-trading), [paper trading](https://docs.alpaca.markets/docs/paper-trading), [plans](https://alpaca.markets/elite), [Smart Router](https://docs.alpaca.markets/docs/alpaca-elite-smart-router),
[forum on live opening orders](https://forum.alpaca.markets/t/opg-orders-not-filled-at-open-price-live-trading/14672) (read as a summary).
Price improvement: [Dyhrberg, Shkilko and Werner, The Retail Execution Quality Landscape](https://conference.nber.org/conf_papers/f187847/f187847.pdf) (introduction and the two figures checked, not read in full).
Passive orders: [Nasdaq on markouts](https://www.nasdaq.com/articles/what-markouts-are-and-why-they-dont-always-matter-2020-07-23) and a study of 1996 S&P 500 orders ([patent text](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/6493682)), both only as search summaries.
