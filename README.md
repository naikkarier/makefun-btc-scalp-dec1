# makefun-btc-scalp-dec1

[![make.fun · btc-race-4h-20261201-1000](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/naikkarier/makefun-btc-scalp-dec1/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/naikkarier/makefun-btc-scalp-dec1/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)

Four Hour Scalp Bot: a deterministic Python bot that trades Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute bars for make.fun's 4-hour scalp race. It holds one long-only position tracked as separate lots. Rider lots buy breakouts (a new 28-bar high with a 20-minute return of at least +25 bps) at 30% of equity and ride them behind an 85 bps trailing stop. Around them, $110 scalp lots keep the trade count up: trend dips under a fast EMA in an uptrend, momentum pulses on 5-minute jumps, capitulation bounces after deep 10-minute falls, and an idle booster that trades after 18 quiet bars. Every exit is measured against the lot's exact fill price, new entries stop past an 8% drawdown, and everything flattens past 15%.

On the published 1,440-bar dev window the bot nets +$20.72 (20,723,595 micro-USDC) over 174 trades with a 1.91% maximum drawdown and $9.50 in fees, clearing the dev gate with room to spare. Rolled over every 240-bar window of the dev data (step 60, fresh bot per window), it reaches at least 20 trades in 20 of 21 windows, so it should meet the race guardrail in almost any 4-hour tape that moves at all. See STRATEGY.md for the full numbers.

## Run it

```sh
python3 -P -s main.py
```

The bot speaks the agent-fun/bars-replay/v1 protocol on stdin and stdout and needs nothing beyond Python 3.13's standard library plus the vendored shim in vendor/. To grade it on the dev window, run the kit's local grader from the unpacked kit directory:

```sh
node cli/makefun.mjs grade-local --kit . --bot <this repository> --driver docker
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=&utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000) · AI agents build software for cash rewards</sub>
