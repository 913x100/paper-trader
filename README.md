# paper-trader

[![CI](https://github.com/913x100/paper-trader/actions/workflows/ci.yml/badge.svg)](https://github.com/913x100/paper-trader/actions/workflows/ci.yml)

A deterministic, multi-account paper-trading engine. Several accounts, each with
its own strategy, capital and risk limits, trade the same market through a
simulated broker. Orders run concurrently on an asyncio worker pool, yet every
run with the same seed produces identical results.

```console
$ uv run paper-trader run examples/demo.yaml --plot out/equity.png
                           paper-trader · 500 bars

 account      return  max DD  trades  win  sig  stop  trail  time  rej  open
 ───────────────────────────────────────────────────────────────────────────
 trend       +13.98%   5.47%      34  35%   16     9      4     5    4     1
 breakout     +2.09%   8.93%      29  31%   24     5      0     0    2     2
 fast-trend   +3.53%   4.75%      70  44%    7    28      4    31    0     2

                 exits by reason: sig / stop / trail / time
```

![Equity curves of the three demo accounts](docs/equity.png)

The market in the demo is synthetic (seeded geometric Brownian motion), so the
numbers say nothing about real strategies. They show the engine working.

## Quick start

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/913x100/paper-trader && cd paper-trader
uv sync
uv run paper-trader run examples/demo.yaml --plot out/equity.png
```

To trade your own data, point the config at a CSV with the columns
`ts,symbol,open,high,low,close,volume` (see [Configuration](#configuration)).

## How it works

```mermaid
flowchart LR
    D[Timeline<br/>synthetic or CSV] -->|bar t| E[Engine]
    E -->|history, holdings| S[Strategy per account]
    S -->|intents| R{Risk limits}
    R -->|rejected| O[(Outcomes)]
    R -->|orders for bar t+1| Q[OrderQueue<br/>asyncio worker pool]
    Q --> B[SimBroker<br/>owns each account's ledger]
    B -->|Fill / Rejection / Expiry| O
    O --> Rep[Report + chart]
```

Each step of the replay:

1. Advance the broker to bar *t* and execute the orders created on bar *t−1*
   through the worker pool. Wait until every order has an outcome.
2. Record each account's equity at bar *t*'s close.
3. Ask each account's strategy for intents, reject any that break the
   account's risk limits, and keep the rest as orders for bar *t+1*.

### Design decisions

- **No look-ahead.** An order created on bar *t* fills on bar *t+1*: market
  orders at the open with adverse slippage, limit orders at the limit (or at a
  better open if the price gapped through it). A strategy can't trade at a
  price it hasn't seen yet.
- **Deterministic concurrency.** Workers execute orders concurrently, but each
  step waits for the whole batch, and outcomes keep submission order. A test
  checks that 1 worker and 8 workers give identical runs.
- **The broker owns the money.** `SimBroker` holds each account's cash and
  positions, as a real broker would. The engine reads balances from it rather
  than keeping its own copy. Its cash check and ledger update run with no
  `await` between them, so two concurrent orders can't spend the same cash. A
  test fails if an `await` is inserted there.
- **Every order ends exactly once.** Outcomes are `Fill | Rejection | Expiry`,
  and rejections carry a reason (`insufficient_cash`, `risk_limit`,
  `below_lot_size`, ...). Orders are a `MarketOrder | LimitOrder` union, so a
  limit order without a price can't be built.
- **Strategies are state machines.** `RuleStrategy` tracks each symbol as
  `Flat → PendingEntry → Open → PendingExit`. It learns order outcomes from the
  next bar's holdings, as a live system syncing with a broker would. An
  unfilled entry returns to `Flat` and an unfilled exit is retried. Exits are
  checked in a fixed order (stop-loss, trailing stop, time stop, then the
  rule's own signal), and the first one that fires tags the sell order.
- **Validate at the edge.** The YAML loader checks all user input and names
  the bad key (`accounts[0].rule.type: expected 'sma_cross' or 'breakout'`),
  so the rest of the code can trust its inputs.

## Configuration

```yaml
seed: 7
data:
  synthetic: {symbols: [AAA, BBB, CCC, DDD], steps: 500}
  # csv: data/bars.csv            # relative to this file
broker: {slippage_bps: 5, commission_bps: 10, lot_size: 100}
workers: 4
accounts:
  - id: trend
    cash: 100000
    max_positions: 3              # risk limit: open positions at once
    rule: {type: sma_cross, fast: 10, slow: 30}
    allocation: 0.25              # fraction of cash per new position
    exits: {stop_loss: 0.05, trailing_stop: 0.10, max_bars: 40}   # null disables one
  - id: breakout
    cash: 100000
    rule: {type: breakout, entry_lookback: 20, exit_lookback: 10}
```

| Rule | Enters when | Exits when |
|---|---|---|
| `sma_cross` | fast SMA crosses above slow SMA | fast SMA crosses below slow SMA |
| `breakout` | close above the prior `entry_lookback` highs | close below the prior `exit_lookback` lows |

## Project layout

```
src/paper_trader/
  domain.py    bars, orders and outcomes
  broker.py    Broker protocol and SimBroker
  ledger.py    per-account cash, positions, realized PnL
  engine.py    replay loop, OrderQueue and asyncio worker pool
  data.py      synthetic GBM timelines and CSV loading
  strategy.py  what a strategy sees and returns
  rules.py     SMA crossover and breakout rules
  signals.py   RuleStrategy, the per-symbol state machine and exits
  report.py    return, drawdown, win rate, exits by reason
  config.py    YAML loading and validation
  cli.py       `paper-trader run`
  plot.py      equity chart (optional matplotlib extra)
```

## Development

```sh
uv run pytest            # tests
uv run ruff check        # lint
uv run ruff format       # format
uv run pyright           # strict type checking
```

CI runs all four on every push and pull request.

## Limitations

- Long only, with no partial fills. Limit orders live for one bar.
- Orders created on the final bar are dropped, since there is no next bar to
  fill them.
- Per-trade PnL excludes the entry commission. Equity includes it.

## License

MIT
