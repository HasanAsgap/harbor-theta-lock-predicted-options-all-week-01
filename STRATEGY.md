# Strategy notes — Harbor Theta Lock

## Objective

Annualized MPPM (gamma = 10) over five NYSE trading-day splits
(28, 29, 30, 31 Dec 2026 and 4 Jan 2027), 252 periods/year:

    MPPM = (252 / (1 - 10)) * ln( mean_t ((1 + r_t) / (1 + rf_t))^-9 )

Gamma 10 punishes variance hard: a single −2% day costs roughly as much
score as five steady +0.2% days earn. That rules out lottery structures
(long straddles/strangles tested at P(MPPM>0) ≈ 23–27%, median deeply
negative after theta and spread) and oversized short premium. The
sweet spot is a modest, defined-risk short-premium position whose daily
P&L is mostly theta with a capped tail.

## Greeks / IV / theta awareness

- **Theta**: the short −1% put decays faster than the long −3% wing;
  net theta is positive every day the spread stays out of the money,
  including the New Year weekend (31 Dec close → 4 Jan close is four
  calendar days of decay inside one scoring split).
- **Vega**: net short vega. Entry IV ≈ 15% (VIX 14.82, 24 Dec) is low,
  which caps the credit; the gate model still clears because realized
  5-session moves in the sample are usually smaller than the strikes'
  distance. An IV spike hurts mark-to-market before it helps theta —
  the 1.5×-credit stop is the guard.
- **Delta/gamma**: net long delta ≈ +0.15–0.25 of one SPY share per
  contract pair at entry, growing if spot falls toward the short
  strike; gamma is the tail risk the wing and stop exist for.
- **Skew**: put skew makes the −1% put richer than a flat-IV model
  prices it; the gate model includes a skew term
  `iv(K) = iv0 * (1 + 1.2 * ln(S0/K))`.

## Sizing

Max loss ≈ 8% of equity (7 contracts × (width − credit)). Sensitivity
in the gate model: 6% → median MPPM +0.39, 8% → +0.48, 10% → +0.53,
12% → +0.66 with a much fatter left tail (p10 −3.8). 8% balances the
paid-zone cutoff (~0.32 in the sibling race) against gamma-10 variance
penalty. One order never exceeds the venue's 25%-of-equity cap;
tranches of 2/2/3 also respect the volume cap and produce ≥ 12 fills
per round trip (gate: ≥ 10 fills, ≥ 80% tagged).

## Execution rules

1. First entry in session on 28 Dec after 09:45 ET (skip opening
   spread chaos), latest 30 Dec. Strikes from live SPY spot:
   short = round(0.99 × spot), long = round(0.97 × spot), expiry
   8 Jan 2027 (after the race ends, so no pin/assignment risk inside
   the window; the position is closed, never held to expiry).
2. Buy the wing first, then sell the short leg — defined risk at all
   times, no naked-short margin question.
3. Mark via the venue's closing touch (short mark = ask, long mark =
   bid): close value = short mark − long mark.
4. Take profit at close value ≤ 40% of credit; stop at loss ≥ 1.5×
   credit; hard flatten 4 Jan 14:30 ET regardless.
5. One re-entry at 4 contracts after an early take-profit (≤ 30 Dec).
6. Session awareness from the account's `equities_options.in_session`
   flag; no orders outside the regular session.
7. Wing-rejection guard (revision after review): if any long-wing
   tranche comes back explicitly rejected/canceled/expired, the entry
   aborts before the short leg is sold and any filled wing is sold
   back — the short put is never naked, and `wing_rejected` does not
   unlock the re-entry path (only an early take-profit does).
8. Credit guard: take-profit/stop arm only when the filled net credit
   per contract is positive. A zero/negative printed credit would make
   the 1.5x-credit stop fire immediately on arithmetic, not on market
   movement; in that case only the hard 4 Jan flatten closes the
   spread, and the fill prices in the log are the evidence to review.

## What would change the verdict

- Entry IV below ~11%: credit too thin, median MPPM < +0.3.
- Quoted spreads persistently above ~5% of mid (venue adds a
  wide-spread penalty above 5%, refuses above 10%): SPY weekly puts
  normally quote 1–3%, but the first fill's actual prices are the
  proof; the bot logs every fill.
- A >2% down day in the first two sessions: stop likely triggers,
  score goes negative, no re-entry after a stop.
