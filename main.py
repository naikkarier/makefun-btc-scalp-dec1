"""Four Hour Scalp Bot: a deterministic 1-minute-bar trader for cbBTC/USDC.

The bot races a 240-bar window, so it has to trade often enough to clear
the 20-trade guardrail without bleeding away the dev profit that gets it
into the race. It holds one long-only position tracked as separate lots,
and every lot exits by its own rule:

- Rider lots carry the money. When the close prints a new 28-bar high
  with a 20-minute return of at least +25 bps, the bot buys a lot worth
  30% of equity (up to three rider lots, at least 11 bars apart) and
  rides it behind an 85 bps trailing stop, for at most 426 bars.
- Trend-dip lots keep the bot busy in an uptrend. While the 10-bar EMA
  sits above the 60-bar EMA and the close holds near it, a dip of 8 bps
  or more under the fast EMA with a 5-minute drop of 10 bps or more
  buys a $110 lot. It exits at +30 bps, at -25 bps, after 24 bars, or
  once the close is back over the fast EMA with at least +19 bps banked.
- Pulse lots buy strength: a 5-minute jump of 12 bps or more while the
  close holds at or above the slow EMA buys one $110 lot, out at
  +50 bps, on an 18 bps trailing stop, or after 40 bars. They supply
  most of the trade count in lively tape.
- Bounce lots buy capitulation: a 10-minute fall of 50 bps or more
  that leaves the close 47 bps or more under the fast EMA buys one
  $110 lot, out at +25 bps, at -25 bps, or after 20 bars.
- An idle booster watches the clock between entries: after 18 bars
  with no new lot in lively tape, a shallow dip or a fresh pulse buys
  a trend-dip lot, so a quiet stretch still produces trades.

Every exit is measured against the lot's exact fill price from the
batch fills, so a rejected order never creates a phantom lot. New
entries stop past an 8% equity drawdown, and past 15% the bot sells
everything and stops, far under the 25% guardrail. No randomness, no
clock, no environment, no files, no network: the same bars always give
the same orders.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
MIN_NOTIONAL = 100_000_000  # $100 in quote units, the engine's floor
LOT = 110_000_000  # $110 scalp lots: cheap impact, safe partial sells
MAX_SLIPPAGE_BPS = 100
WARMUP = 32  # bars of history before the first entry
ENTRY_DD = 0.08
HALT_DD = 0.15

EMA_FAST = 10
EMA_SLOW = 60
TREND_TOL_BPS = 7
VOL_MIN_BPS = 7  # mean absolute 5-minute return over 30 bars
SPACING_BPS = 17  # minimum distance between two trend-dip lots

RIDER_MAX = 3
RIDER_MOM_BPS = 25  # 20-minute return needed for a breakout entry
RIDER_HIGH_BARS = 28
RIDER_FRAC = 0.30  # of equity per rider lot
RIDER_TRAIL_BPS = 85
RIDER_HOLD = 426
RIDER_GAP = 11

DIP_DEV_BPS = 8  # close this far under the fast EMA
DIP_R5_BPS = 10  # with a 5-minute drop at least this deep
DIP_TP_BPS = 30
DIP_SL_BPS = 25
DIP_HOLD = 24
DIP_ANCHOR_GAIN_BPS = 19
DIP_GAP = 12
DIP_MAX = 1

PULSE_R5_BPS = 12  # 5-minute jump that buys a pulse lot
PULSE_TP_BPS = 50
PULSE_TRAIL_BPS = 18
PULSE_HOLD = 40
PULSE_GAP = 9

BOUNCE_R10_BPS = 50  # 10-minute fall that marks capitulation
BOUNCE_DEV_BPS = 47  # close this far under the fast EMA
BOUNCE_TP_BPS = 25
BOUNCE_SL_BPS = 25
BOUNCE_HOLD = 20
BOUNCE_GAP = 7

BOOST_GAP = 18  # bars without an entry before the booster acts


class Lot:
    """One filled buy: its kind, quantity, exact fill price and peak close."""

    __slots__ = ("kind", "qty", "price", "seq", "peak", "selling")

    def __init__(self, kind, qty, price, seq, peak):
        self.kind = kind
        self.qty = qty
        self.price = price
        self.seq = seq
        self.peak = peak
        self.selling = False


class Bot:
    def __init__(self):
        self.closes = []
        self.ema_fast = None
        self.ema_slow = None
        self.lots = []
        self.pending = {}  # client_id -> ("buy", kind) or ("sell", lot)
        self.last_entry = {"rider": -10**9, "dip": -10**9, "pulse": -10**9, "bounce": -10**9}
        self.peak_equity = None
        self.stopped = False
        self.counter = 0

    def _cid(self, tag):
        self.counter += 1
        return f"{tag}{self.counter}"

    def _ret(self, horizon):
        n = len(self.closes)
        if n <= horizon:
            return None
        return (self.closes[-1] / self.closes[-1 - horizon] - 1) * 1e4

    def _volatility(self):
        # Mean absolute 5-minute return over the last 30 bars, in bps.
        n = len(self.closes)
        if n < 36:
            return None
        total = 0.0
        for i in range(n - 30, n):
            total += abs((self.closes[i] / self.closes[i - 5] - 1) * 1e4)
        return total / 30

    def _apply_fills(self, batch, close):
        for fill in batch["fills"]:
            record = self.pending.pop(fill["client_id"], None)
            if record is None:
                continue
            side, payload = record
            if fill["status"] != "filled":
                if side == "sell":
                    payload.selling = False
                continue
            if side == "buy":
                lot = Lot(payload, int(fill["qty"]), int(fill["price"]), batch["seq"], close)
                self.lots.append(lot)
                self.last_entry[payload] = batch["seq"]
            else:
                if payload in self.lots:
                    self.lots.remove(payload)

    def _exit_orders(self, close, seq):
        orders = []
        for lot in self.lots:
            if close > lot.peak:
                lot.peak = close
            if lot.selling:
                continue
            held = seq - lot.seq
            gain = (close / lot.price - 1) * 1e4
            sell = self.stopped
            if lot.kind == "rider":
                trail = (close / lot.peak - 1) * 1e4
                if trail <= -RIDER_TRAIL_BPS or held >= RIDER_HOLD:
                    sell = True
            elif lot.kind == "pulse":
                trail = (close / lot.peak - 1) * 1e4
                if gain >= PULSE_TP_BPS or trail <= -PULSE_TRAIL_BPS or held >= PULSE_HOLD:
                    sell = True
            elif lot.kind == "bounce":
                if gain >= BOUNCE_TP_BPS or gain <= -BOUNCE_SL_BPS or held >= BOUNCE_HOLD:
                    sell = True
            else:  # dip lot
                if gain >= DIP_TP_BPS or gain <= -DIP_SL_BPS or held >= DIP_HOLD:
                    sell = True
                elif close >= self.ema_fast and gain > DIP_ANCHOR_GAIN_BPS:
                    sell = True
            if sell:
                cid = self._cid("s")
                self.pending[cid] = ("sell", lot)
                lot.selling = True
                orders.append({"side": "sell", "client_id": cid, "symbol": SYMBOL,
                               "qty": lot.qty, "max_slippage_bps": MAX_SLIPPAGE_BPS})
        return orders

    def _entry_orders(self, state, close, seq, drawdown):
        orders = []
        if self.stopped or drawdown >= ENTRY_DD or seq < WARMUP:
            return orders
        r5 = self._ret(5)
        r20 = self._ret(20)
        vol = self._volatility()
        cash_left = state.cash
        riders = sum(1 for lot in self.lots if lot.kind == "rider")
        dips = [lot for lot in self.lots if lot.kind == "dip"]

        def buy(kind, amount):
            nonlocal cash_left
            amount = min(amount, cash_left)
            if amount < MIN_NOTIONAL:
                return
            cid = self._cid("b")
            self.pending[cid] = ("buy", kind)
            orders.append({"side": "buy", "client_id": cid, "symbol": SYMBOL,
                           "notional_quote_units": amount, "max_slippage_bps": MAX_SLIPPAGE_BPS})
            cash_left -= amount

        # Rider: a fresh high with real 20-minute momentum behind it.
        if riders < RIDER_MAX and r20 is not None and r20 >= RIDER_MOM_BPS:
            if seq - self.last_entry["rider"] >= RIDER_GAP:
                window = self.closes[-RIDER_HIGH_BARS:]
                if close >= max(window):
                    buy("rider", int(state.equity * RIDER_FRAC))

        # Trend dip: buy a shallow dip while the trend points up.
        trend_up = self.ema_fast > self.ema_slow and close >= self.ema_slow * (1 - TREND_TOL_BPS / 1e4)
        if len(dips) < DIP_MAX and trend_up and r5 is not None and vol is not None and vol >= VOL_MIN_BPS:
            dev = (close / self.ema_fast - 1) * 1e4
            spaced = all(abs((close / lot.price - 1) * 1e4) >= SPACING_BPS for lot in dips)
            if dev <= -DIP_DEV_BPS and r5 <= -DIP_R5_BPS and spaced and seq - self.last_entry["dip"] >= DIP_GAP:
                buy("dip", LOT)

        # Pulse: buy a fresh jump while the close holds over the slow EMA.
        pulses = sum(1 for lot in self.lots if lot.kind == "pulse")
        if pulses < 1 and r5 is not None and close >= self.ema_slow and seq - self.last_entry["pulse"] >= PULSE_GAP:
            if r5 >= PULSE_R5_BPS:
                buy("pulse", LOT)

        # Idle booster: a long quiet stretch in lively tape buys a dip lot
        # on a shallow dip or a fresh pulse, whichever shows first.
        if vol is not None and vol >= VOL_MIN_BPS and r5 is not None:
            since = seq - max(self.last_entry.values())
            dev = (close / self.ema_fast - 1) * 1e4
            if since >= BOOST_GAP and len(dips) < DIP_MAX + 1 and ((dev <= -4 and r5 <= -3) or r5 >= 10):
                buy("dip", LOT)

        # Bounce: buy capitulation, a deep 10-minute fall far under the EMA.
        r10 = self._ret(10)
        bounces = sum(1 for lot in self.lots if lot.kind == "bounce")
        if bounces < 1 and r10 is not None and vol is not None and vol >= VOL_MIN_BPS:
            dev = (close / self.ema_fast - 1) * 1e4
            if r10 <= -BOUNCE_R10_BPS and dev <= -BOUNCE_DEV_BPS and seq - self.last_entry["bounce"] >= BOUNCE_GAP:
                buy("bounce", LOT)
        return orders

    def on_batch(self, state, batch):
        bar = None
        for item in batch["bars"]:
            if item["symbol"] == SYMBOL:
                bar = item
        if bar is None:
            return []
        close = int(bar["c"])
        self._apply_fills(batch, close)
        self.closes.append(close)
        kf = 2 / (EMA_FAST + 1)
        ks = 2 / (EMA_SLOW + 1)
        self.ema_fast = close if self.ema_fast is None else self.ema_fast + kf * (close - self.ema_fast)
        self.ema_slow = close if self.ema_slow is None else self.ema_slow + ks * (close - self.ema_slow)
        if self.peak_equity is None or state.equity > self.peak_equity:
            self.peak_equity = state.equity
        drawdown = (self.peak_equity - state.equity) / self.peak_equity if self.peak_equity else 0.0
        if drawdown >= HALT_DD:
            self.stopped = True
        orders = self._exit_orders(close, batch["seq"])
        orders += self._entry_orders(state, close, batch["seq"], drawdown)
        return orders


BOT = Bot()


def on_batch(state, batch):
    return BOT.on_batch(state, batch)


if __name__ == "__main__":
    makefun_bars.run(on_batch)
