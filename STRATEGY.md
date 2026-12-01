# Strategy: Four Hour Scalp Bot

## The problem this bot solves

The race window is 240 one-minute bars, and an entry with fewer than 20
filled trades ranks below every entry that meets the guardrail. A
cautious bot that only trades strong breakouts makes money on the dev
window but starves in a 4-hour race: an earlier bot built the same way
reached 20 trades in only 2 of 21 rolling 240-bar windows. The opposite
failure is just as fatal: forced churn pays about 15 bps a round trip
on a $110 lot (4 bps fee and 2 bps slippage each way, plus roughly
1.5 bps of pool impact per side at the dev window's depth), so trading
for its own sake loses money on dev and never reaches the race at all.

This bot splits the job. A few large rider lots earn the money, and
several small scalp lots, each with its own trigger and exit, supply
the trade count at the cheapest lot size the $100 minimum notional
allows with a safety margin.

## Lots and rules

The bot keeps one long-only position as a book of lots. A lot is
created only from a filled buy in the batch fills, with the fill's
exact price, quantity and bar. Every exit compares the close with that
exact price, never with the decision bar's close. Orders carry
max_slippage_bps 100. Indicators: EMA(10) and EMA(60) seeded on the
first close, 5/10/20-minute returns, and volatility as the mean
absolute 5-minute return over 30 bars. No entry before bar 32.

- Rider lots (the money). Entry: the close is a new 28-bar high and
  the 20-minute return is at least +25 bps. Size 30% of equity, up to
  three lots, at least 11 bars between entries. Exit: 85 bps trailing
  stop from the peak close since entry, or 426 bars held.
- Trend-dip lots. Entry: EMA(10) above EMA(60), the close within 7 bps
  of the slow EMA, the close at least 8 bps under the fast EMA, the
  5-minute return at most -10 bps, volatility at least 7 bps, at most
  one open, 12 bars between entries. Size $110. Exit: +30 bps, -25 bps,
  24 bars, or the close back over the fast EMA with more than +19 bps.
- Pulse lots. Entry: 5-minute return at least +12 bps with the close
  at or above EMA(60), at most one open, 9 bars between entries. Size
  $110. Exit: +50 bps, 18 bps trailing stop, or 40 bars.
- Bounce lots. Entry: 10-minute return at most -50 bps and the close
  at least 47 bps under the fast EMA, volatility at least 7 bps, at
  most one open, 7 bars between entries. Size $110. Exit: +25 bps,
  -25 bps, or 20 bars.
- Idle booster. After 18 bars with no new lot, in tape with volatility
  at least 7 bps, a shallow dip (close 4 bps under the fast EMA with a
  5-minute return of -3 bps or worse) or a fresh pulse (5-minute
  return +10 bps or better) buys a trend-dip lot. This is what keeps
  quiet 4-hour windows trading.

Risk: no new entries past an 8% drawdown from peak equity; past 15%
the bot sells every lot and stops. Neither rule fired on dev.

## How it was verified

The build machine has Python 3.12 and no docker, so the official
grade-local cannot run a Python bot there. Instead a local replay
driver speaks the real agent-fun/bars-replay/v1 protocol to the bot
subprocess and applies the harness fill model in exact integer math
ported from the kit's harness source (fee 4 bps, slippage 2 bps,
constant-product impact against each bar's open depth, fills at the
next bar's open, decision checks in engine order). The driver was
validated against the official grader first: on the ema-cross baseline
the official grade-local reports net PnL -74,318,346 micro-USDC, 56
trades, max drawdown 0.079866757 and fees 21,563,135, and the driver
reproduces all four numbers exactly. The bot's own numbers below come
from that driver and should match the server's dev grade.

## Dev window results (1,440 bars)

- Net PnL: +20,723,595 micro-USDC (+$20.72), so the dev gate passes
- Trades: 174 filled orders (the final flatten excluded)
- Maximum drawdown: 0.019120448 (1.91%, guardrail allows 25%)
- Fees: 9,495,270 micro-USDC ($9.50)
- Rejected orders: 1, an after_end rejection of an order sent on the
  last bar, which costs nothing
- Net PnL per 4-hour block: -$3.09, -$9.08, +$8.23, +$5.38, +$15.52,
  +$3.77. The first two blocks are a falling tape where the scalp lots
  bleed a little; the rider lots earn it back many times over once the
  trend turns.
- Determinism: three runs over the protocol give byte-identical
  replies, sha256 14dc8bfc4481356857e08681dc20444e9e5a71a16e9868b2ab151631daf731f5
- A fill-handling unit test passes: a rejected buy creates no lot, a
  filled buy records its exact fill price, a rejected sell keeps its
  lot, and a filled sell removes exactly the lot it was sent for.

## Baseline comparison (same dev window, same replay)

| Bot | Net PnL | Trades | Max drawdown |
| --- | --- | --- | --- |
| buy-and-hold | +$25.32 | 1 | 3.31% |
| momentum | +$19.38 | 1 | 3.31% |
| **this bot** | **+$20.72** | **174** | **1.91%** |
| hold-cash | $0.00 | 0 | 0.00% |
| rsi-bollinger | -$13.57 | 14 | 1.90% |
| adx-momentum | -$53.91 | 28 | 5.84% |
| ema-cross | -$74.32 | 56 | 7.99% |

Buy-and-hold and momentum earn a little more on this rising window
but make a single trade, so on the race window they rank below every
entry that meets the 20-trade guardrail. Among bots that trade enough
to meet it, this bot is the only profitable one, by a wide margin.

## Rolling 240-bar windows (step 60, fresh bot per window)

- Windows with at least 20 trades: 20 of 21 (the exception makes 15
  trades and +$5.98, a steady climb where the riders simply hold)
- Profitable windows: 8 of 21
- Sum of window PnLs: +$5.37 (windows overlap, so this is a robustness
  signal, not a return)
- Worst window: -$7.58, worst drawdown 1.16%

The losing windows are the falling first half of the dev day: the bot
keeps trading there, as the guardrail demands, and pays about $3 to
$8 per 4 hours for it. The winning windows are the rising second
half, up to +$17.93. In a flat race window the bot should finish
within a few dollars of zero while still clearing 20 trades; in a
rising one the riders should put it well ahead; in a falling one it
loses slowly but stays ranked, because every guardrail-meeting entry
ranks above every entry that misses the bar, and prizes go to the 50
highest net PnLs even when some are below zero.

## Ideas tested and dropped

- Pure dip scalping (buy every dip under an EMA, no trend filter):
  lost $14 to $19 on dev. Dips in a falling tape keep falling.
- Pure momentum scalping (buy every 5-minute jump): lost about $5 on
  dev standalone. The jump is mostly spent by the time the fill lands
  a minute later; pulse lots only pay as a supplement to the riders.
- A single large breakout lot with a wide trail: +$12.49 on dev but 9
  trades in 24 hours, hopeless for a 240-bar guardrail.
- Grid ladders of $100 lots under a slow anchor: reached about 21
  trades per 4 hours but lost $2 to $9 per 24 hours, which fails the
  dev gate.
- Bigger scalp lots ($150 to $200): fewer, pricier round trips; dev
  PnL fell and rolling-window losses deepened. The $110 lot is the
  cheapest size that keeps a partial sell safely over the $100
  minimum notional.
- A tighter rider trail (68 bps instead of 85): dev PnL collapsed to
  -$7.36. The trail has to survive the dev window's ordinary 60 to
  80 bps pullbacks inside a rising trend.
- Removing the pulse lots: dev PnL rose to +$25.83 but rolling windows
  with 20 or more trades fell from 20 to 0. Activity is the point of
  the race; the $5 of dev profit is the price of meeting the bar.
