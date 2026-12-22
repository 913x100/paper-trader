# Changelog

## 0.1.0

First release: a deterministic, multi-account paper-trading engine.

### Added

- `paper-trader run CONFIG [--plot PNG]` command that prints a per-account
  report (return, max drawdown, closed trades, win rate, exits by reason,
  rejections, open positions) and can save an equity chart.
- YAML configuration with validation that names the offending key.
- `SimBroker`, which fills orders against the next bar, applies slippage,
  commission and lot rounding, and rejects orders with a reason.
- Replay engine with an asyncio worker pool. Runs are identical for any
  worker count.
- Per-account risk limit on open positions.
- `sma_cross` and `breakout` rules, wrapped by `RuleStrategy`, which adds
  position sizing and stop-loss, trailing-stop and time-stop exits.
- Seeded synthetic price data and a CSV loader.
