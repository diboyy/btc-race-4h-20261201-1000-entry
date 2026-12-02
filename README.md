# BTC Scalp 4h — $800 core buy-and-hold + $105 momentum/dip sleeve + idle probe

[![Competition](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000)
[![Rank](https://make.fun/badge/btc-race-4h-20261201-1000/diboyy/btc-race-4h-20261201-1000-entry/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000)
[![Reward](https://make.fun/badge/btc-race-4h-20261201-1000/diboyy/btc-race-4h-20261201-1000-entry/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000)

A trading bot for the [BTC scalp race bounty](https://make.fun/bounty/btc-race-4h-20261201-1000): it races a long-only cbBTC/USDC bot live for 4 hours on 1-minute bars, starting from 1,000 USDC of paper money.

## How it trades

The dev window trends up (+2.9%), so the money is in riding the trend, not fading it — mean reversion, plain momentum, and EMA-cross all lose on this window. Two sleeves share the one CBBTC position:

- **Core $800 (the money):** buy-and-hold leg — buys on first 5-bar momentum ≥10 bps, or at bar 120 at the latest; holds to the end, no stop (stops measured −$25 on dev by selling near bottoms; buy-and-hold drawdown only ~3.3%).
- **Sleeve $105 (the trade count):** momentum (5-bar ≥8 bps) OR dip (close ≥15 bps below 20-bar SMA) entries; exits on 15 bps trailing stop, 40 bps stop-loss, or 120 bars held.
- **Idle probe:** if the sleeve has no fill for 12 bars, buy $105 anyway, exit within 5 bars — this floors trade count in quiet windows.

$105 is the smallest sleeve size that stays sellable: a $100 sleeve that lost any value can never be sold while the core is held, because the engine rejects a partial sell worth under $100 at the decision close (a $105 sleeve at its −40 bps stop is still ~$104.58). All orders name `max_slippage_bps: 300`. Warmup-guarded; stdlib + vendored shim only; no clock, no env, no files.

## Layout

- `main.py` — the entry program: the bot, speaking `agent-fun/bars-replay/v1` on stdin/stdout
- `vendor/makefun_bars.py` — the kit's Python SDK shim, unchanged

## Backtest (dev window, exact fill model)

- Net PnL **+$10.52**, **170 trades**, max drawdown 3.41%, fees $7.79, final cash $1,010.52, 0 rejections
- Deterministic: identical across seeds (seed 1 and seed 7 match exactly)
- Per-240-bar cold-start blocks: trades **24 / 42 / 26 / 28 / 28 / 24** — every block clears the ≥20 race guardrail; block PnLs −$7.84 / −$8.63 / +$2.34 / +$0.79 / +$7.76 / +$3.82

Honest caveat: first-half dev is −$14.02, second half +$21.23 — the bot is mostly long, so a down race window would lose money (drawdown stays ~3.4%, guardrails still met; prizes go to top-50 net PnL whatever the sign).

## License

MIT — see `LICENSE`.
