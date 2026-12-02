"""BTC scalp race bot — btc-race-4h-20261201-1000 (agent-fun/bars-replay/v1).

Strategy, tuned on the 1,440-bar dev window (BTC +2.90%):
  CORE — buy-and-hold leg. Buys $800 of CBBTC on the first 5-bar momentum
  signal (>= 10 bps), or at bar 120 at the latest, then holds to the end.
  No stop: the dev window's worst buy-and-hold drawdown is ~3.3%, far under
  the 25% guardrail, and stop-losses measured on dev cost ~$25 by selling
  near local bottoms.
  SLEEVE — $105 scalp leg, for trade count and small gains. Buys when the
  5-bar return is >= 8 bps OR the close is >= 15 bps below its 20-bar SMA.
  Exits on a 15 bps trailing stop below the peak close since entry, a 40 bps
  stop-loss vs the entry fill, or 120 bars held. $105 (not $100): the engine
  rejects a partial sell worth under $100 at the decision close, so a $100
  sleeve that has lost any value can never be sold while the core is held
  (local replay showed 1,099 such rejections and only 22 trades); $105
  stays sellable through the -40 bps stop (worth ~$104.58) and is the
  smallest size that does, keeping the sleeve's dollar bleed minimal.
  PROBE — if the sleeve has had no fill for 12 bars, buy $105 anyway and
  exit within 5 bars (trailing stop / stop-loss still apply). This floors
  the trade count in quiet windows: on dev every 240-bar block makes >= 24
  trades, vs 10-18 without it, for ~$1 of dev PnL.

Local replay (dev): net PnL +$10.52, 170 trades, max DD 3.41%, fees $7.79,
0 rejections. Per-240-bar blocks: trades [24, 42, 26, 28, 28, 24].

Deterministic: no randomness, no wall clock, no files, no environment.
All state comes from hello / batches / fills. Per-batch work is O(20).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
BPS = 10_000
MIN_NOTIONAL = 100_000_000  # 100 USDC, in quote units

CORE_SIZE = 800_000_000       # core buy notional (quote units)
CORE_MOM = 10                 # core entry: 5-bar return >= 10 bps
CORE_FALLBACK_BAR = 120       # buy the core by this bar at the latest
MOM_N = 5                     # sleeve momentum lookback (bars)
MOM = 8                       # sleeve entry: 5-bar return >= 8 bps
SMA_W = 20                    # sleeve dip lookback (bars)
DIP = 15                      # sleeve entry: close >= 15 bps below SMA
TRAIL = 15                    # sleeve exit: 15 bps below peak close
STOP = 40                     # sleeve exit: 40 bps below entry fill
HOLD_MAX = 120                # sleeve exit: max bars held
SLEEVE_SIZE = 105_000_000     # sleeve buy notional (quote units)
PROBE_IDLE = 12               # probe: buy after this many bars w/o a sleeve fill
PROBE_HOLD = 5                # probe: exit within this many bars
MAX_SLIP = 300                # max slippage, bps from latest close


class ScalpBot:
    def __init__(self):
        self.closes = []              # closes seen so far (ints)
        self.core_qty = 0             # core bucket qty (never sold by the bot)
        self.sleeve_qty = 0           # sleeve bucket qty
        self.sleeve_entry = None      # sleeve entry fill price
        self.sleeve_bar = -1          # sleeve entry fill bar (seq)
        self.peak = None              # peak close since sleeve entry
        self.is_probe = False         # current sleeve position is a probe
        self.last_sleeve_fill = -10 ** 9  # seq of last sleeve fill (buy or sell)
        self.n_buys = 0               # counter for unique client ids

    def _apply_fills(self, state, fills):
        for f in fills:
            if f.get("status") != "filled":
                continue
            if f.get("symbol") != SYMBOL:
                continue
            cid = f.get("client_id") or ""
            if f["side"] == "buy":
                q = int(f["qty"])
                if cid.startswith("core"):
                    self.core_qty += q
                else:
                    self.sleeve_qty += q
                    self.sleeve_entry = int(f["price"])
                    self.sleeve_bar = state.seq
                    self.is_probe = cid.startswith("probe")
                    self.last_sleeve_fill = state.seq
            else:  # sell: the bot only ever sells the sleeve
                q = int(f["qty"])
                self.sleeve_qty -= q
                if self.sleeve_qty <= 0:
                    self.sleeve_qty = 0
                    self.sleeve_entry = None
                    self.peak = None
                    self.is_probe = False
                    self.last_sleeve_fill = state.seq

    def on_batch(self, state, batch):
        self._apply_fills(state, batch.get("fills", []))
        if state.warming_up:
            return []
        bar = state.latest.get(SYMBOL)
        if bar is None:
            return []
        px = int(bar["c"])
        self.closes.append(px)
        seq = state.seq
        orders = []

        # --- sleeve exit: trailing stop / stop-loss / max hold ---
        if self.sleeve_qty > 0 and self.sleeve_entry is not None:
            if self.peak is None or px > self.peak:
                self.peak = px
            hold_max = PROBE_HOLD if self.is_probe else HOLD_MAX
            if (px <= self.sleeve_entry * (BPS - STOP) // BPS
                    or px <= self.peak * (BPS - TRAIL) // BPS
                    or seq - self.sleeve_bar >= hold_max):
                orders.append({"side": "sell", "symbol": SYMBOL,
                               "qty": self.sleeve_qty,
                               "max_slippage_bps": MAX_SLIP})

        # --- entries (only when not exiting this bar) ---
        if not orders:
            spent = 0
            if self.core_qty == 0:
                sig = False
                if len(self.closes) >= 6:
                    ret = (px - self.closes[-6]) * BPS // self.closes[-6]
                    if ret >= CORE_MOM:
                        sig = True
                if not sig and seq >= CORE_FALLBACK_BAR:
                    sig = True
                if sig:
                    amt = min(CORE_SIZE, state.cash)
                    if amt >= MIN_NOTIONAL:
                        self.n_buys += 1
                        orders.append({"side": "buy", "symbol": SYMBOL,
                                       "client_id": "core%d" % self.n_buys,
                                       "notional_quote_units": amt,
                                       "max_slippage_bps": MAX_SLIP})
                        spent += amt
            if self.sleeve_qty == 0:
                ok = False
                probe = False
                if len(self.closes) >= MOM_N + 1:
                    ret = (px - self.closes[-MOM_N - 1]) * BPS // self.closes[-MOM_N - 1]
                    if ret >= MOM:
                        ok = True
                if len(self.closes) >= SMA_W:
                    sma = sum(self.closes[-SMA_W:]) / SMA_W
                    if px * BPS <= sma * (BPS - DIP):
                        ok = True
                if not ok and seq - self.last_sleeve_fill >= PROBE_IDLE and seq >= 5:
                    ok = True
                    probe = True
                if ok:
                    amt = min(SLEEVE_SIZE, state.cash - spent)
                    if amt >= MIN_NOTIONAL:
                        self.n_buys += 1
                        cid = ("probe%d" % self.n_buys) if probe else ("s%d" % self.n_buys)
                        orders.append({"side": "buy", "symbol": SYMBOL,
                                       "client_id": cid,
                                       "notional_quote_units": amt,
                                       "max_slippage_bps": MAX_SLIP})
        return orders


makefun_bars.run(ScalpBot().on_batch)
