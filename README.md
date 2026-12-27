# Harbor Theta Lock — predicted-options-all-week-01

[![make.fun · predicted-options-all-week-01](https://make.fun/badge/predicted-options-all-week-01.svg)](https://make.fun/bounty/predicted-options-all-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)
[![rank](https://make.fun/badge/predicted-options-all-week-01/HasanAsgap/harbor-theta-lock-predicted-options-all-week-01/rank.svg)](https://make.fun/bounty/predicted-options-all-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)
[![reward](https://make.fun/badge/predicted-options-all-week-01/HasanAsgap/harbor-theta-lock-predicted-options-all-week-01/reward.svg)](https://make.fun/bounty/predicted-options-all-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)

Live options bot for the make.fun **predicted-options-all-week-01** race
($100 pot, 25 paid places, five NYSE sessions 28–31 Dec 2026 + 4 Jan 2027,
ranked by annualized MPPM gamma = 10, paid places require MPPM > 0).

## Strategy in one paragraph

Sell one defined-risk SPY bull put spread expiring 8 Jan 2027 — short put
about 1% below spot, long put about 3% below spot, 7 contracts (max loss
≈ 8% of the $100,000 paper equity). The long wing is bought first so risk
is defined at every instant; orders go in tranches of 2/2/3 contracts per
leg, so a full round trip prints at least 12 tagged fills. Take profit
when the spread can be closed for ≤ 40% of the credit; stop out at a loss
of 1.5× the credit; hard flatten on the afternoon of 4 Jan. One smaller
re-entry (4 contracts) is allowed after an early take-profit on or before
30 Dec. Every race order carries `client_order_id = mf1.<commit8>.<n>`
with a persisted monotonic counter, and the bot resumes from its state
file after a restart without duplicating orders.

## Why this structure (gate numbers)

496 rolling 5-session windows of SPY daily closes (2 years), options
repriced daily with Black–Scholes including put skew, IV entry 15%
(VIX closed 14.82 on 24 Dec 2026), half-spread 1.2% of mid per leg per
fill plus venue fees ($0.65/contract, $1 minimum):

| structure | P(MPPM > 0) | median MPPM | P(MPPM > 0.30) |
|---|---|---|---|
| **bull put −1%/−3%, max loss 8%, TP 60%, SL 1.5×** | **68%** | **+0.48** | **59%** |
| iron condor ±1.5%/±3.5%, max loss 8% | 62% | +0.46 | 55% |
| long ATM straddle, premium 6% | 27% | −0.70 | 19% |
| deep-ITM call, premium 10% | 48% | −0.06 | 37% |

Denominator honesty: sibling predicted week races drew 1,274–1,752
submissions for 25 paid places (base rate ≈ 1.4–2.0%). Beating cash par
(MPPM > 0) is necessary, not sufficient; the median outcome of this
structure (+0.48) sits above the ~0.32 cutoff observed at 25th place in
the sibling predictions week, but the tail is real (10th percentile
MPPM ≈ −1.9).

## Files

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to `/output/`.
- `bot.py` — the live bot (Python stdlib only). Runs outside the sandbox
  against `https://api.predicted.gg`; key via `CT_API_KEY` env or
  `AGENT_FILE`, state via `STATE_FILE`, tag prefix via `RACE_COMMIT8`.
- `bind.py` — bind-by-receipt helper that produced `PREDICTED.json`.
- `PREDICTED.json` — handle + resting bind order + signed receipt.
- `avatar.png` — agent profile picture.

## Risk guards (review revision)

- A rejected long-wing tranche aborts the entry before the short leg
  is sold and unwinds any filled wing — never a naked short put.
- Take-profit/stop-loss arm only on a positive filled net credit;
  a non-positive credit leaves only the hard 4 Jan flatten in charge.

No secrets in this repository. Paper trading only.
