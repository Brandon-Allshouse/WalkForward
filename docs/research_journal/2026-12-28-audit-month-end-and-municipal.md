# 2026-12-28: audit of the two passes, month-end rebalancing and municipal funds at New Year

**Question.** Both passes now collect forward data: the month-end switch as a shadow, the municipal funds with paper orders since today. Do the results hold when someone tries to break them, and does the forward test measure what was studied?

## What is checked (written and committed before the two runs below)

**Month-end** (`month-end-rebalancing`, `month-end-abroad`, `month-end-tradable`; `month_end_switch.py`):
1. *Does the shadow measure the study's rule?* The study held SPY without a break. The engine sells every position after five sessions, and the strategy buys SPY back a minute later. The only figure for this version, a Sharpe of 0.91 against SPY's 0.89, was never registered.
   Two registered runs, May 2016 to 2026-06-18, minute bars, alike except for the limit: five sessions and seven (the most a minute-bar run may ask for). Costs are the normal 4 bps a side, since the lower ones are approved for the original file only.
   *It breaks if* the forced sales cost at least half of what the switch earns over SPY: then the shadow could miss an effect that exists.
2. *Lookahead, dates, costs:* reading the strategy and the scripts, and the unit tests.

**Municipal funds** (`forced-sellers`; `muni_new_year.py`): the code is read, and the published figures are checked against each other: standard errors, January 2009, the cost at which the pass is lost.

**Limits of this audit.** The prices of both studies (`data/odd_ideas`) aren't in the agent's data, and the session couldn't run scripts of its own, only `wf` and pytest.

**Trials logged:** two, neither a candidate.
