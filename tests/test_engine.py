import asyncio
from collections.abc import Sequence
from datetime import datetime, timedelta

import pytest

from paper_trader.broker import SimBrokerConfig
from paper_trader.data import Timeline, synthetic
from paper_trader.domain import (
    AccountId,
    Bar,
    Fill,
    MarketOrder,
    Order,
    OrderOutcome,
    Rejection,
    RejectReason,
    Side,
)
from paper_trader.engine import AccountConfig, AsyncioOrderQueue, RunResult, run
from paper_trader.ledger import Ledger
from paper_trader.strategy import Intent, StrategyContext

NO_COSTS = SimBrokerConfig(slippage_bps=0, commission_bps=0, lot_size=100)
DAY0 = datetime(2027, 1, 4)


def flat_timeline(closes: Sequence[float], symbol: str = "AAA") -> Timeline:
    """Bars whose open equals the previous close, so fill prices are easy to predict."""
    timeline: Timeline = []
    open_ = closes[0]
    for i, close in enumerate(closes):
        lo, hi = min(open_, close), max(open_, close)
        bar = Bar(symbol, DAY0 + timedelta(days=i), open_, hi, lo, close, 1_000)
        timeline.append({symbol: bar})
        open_ = close
    return timeline


class Never:
    def on_bar(self, ctx: StrategyContext) -> Sequence[Intent]:
        return []


class BuyOnFirstBar:
    def __init__(self, *symbols: str, qty: int = 100) -> None:
        self.symbols = symbols
        self.qty = qty

    def on_bar(self, ctx: StrategyContext) -> Sequence[Intent]:
        if len(next(iter(ctx.history.values()))) > 1:
            return []
        return [Intent(s, Side.BUY, self.qty) for s in self.symbols]


class BuyEveryBar:
    def on_bar(self, ctx: StrategyContext) -> Sequence[Intent]:
        return [Intent("AAA", Side.BUY, 100)]


def go(timeline: Timeline, *accounts: AccountConfig, workers: int = 4) -> RunResult:
    return asyncio.run(run(timeline, accounts, NO_COSTS, workers))


def test_empty_timeline_gives_an_empty_result() -> None:
    result = go([], AccountConfig("a1", BuyEveryBar(), cash=10_000))
    assert result.outcomes == []
    assert result.equity == {"a1": []}
    assert result.ledgers["a1"].cash == 10_000


def test_strategy_that_never_trades_keeps_flat_equity() -> None:
    result = go(flat_timeline([10, 11, 12]), AccountConfig("a1", Never(), cash=10_000))
    assert result.outcomes == []
    assert [p.equity for p in result.equity["a1"]] == [10_000] * 3


def test_order_from_bar_t_fills_at_open_of_bar_t_plus_1() -> None:
    timeline = flat_timeline([10, 12, 13])
    result = go(timeline, AccountConfig("a1", BuyOnFirstBar("AAA"), cash=10_000))
    [fill] = result.outcomes
    assert isinstance(fill, Fill)
    assert fill.ts == timeline[1]["AAA"].ts
    assert fill.price == timeline[1]["AAA"].open == 10  # bar 1 opens at bar 0's close


def test_equity_marks_positions_to_the_close() -> None:
    result = go(flat_timeline([10, 12, 13]), AccountConfig("a1", BuyOnFirstBar("AAA"), cash=10_000))
    # bought 100 @ 10 on bar 1: 9,000 cash + 100 x close
    assert [p.equity for p in result.equity["a1"]] == [10_000, 10_200, 10_300]


def test_orders_created_on_the_last_bar_are_dropped() -> None:
    result = go(flat_timeline([10]), AccountConfig("a1", BuyEveryBar(), cash=10_000))
    assert result.outcomes == []


def test_risk_limit_caps_new_positions() -> None:
    timeline = synthetic(["AAA", "BBB"], 3, seed=1)
    account = AccountConfig("a1", BuyOnFirstBar("AAA", "BBB"), cash=100_000, max_positions=1)
    result = go(timeline, account)
    rejected = [o for o in result.outcomes if isinstance(o, Rejection)]
    filled = [o for o in result.outcomes if isinstance(o, Fill)]
    assert [r.reason for r in rejected] == [RejectReason.RISK_LIMIT]
    assert [f.order.symbol for f in filled] == ["AAA"]


def test_runs_are_deterministic_regardless_of_worker_count() -> None:
    timeline = synthetic(["AAA", "BBB", "CCC"], 60, seed=3)

    def accounts() -> list[AccountConfig]:
        return [AccountConfig(f"a{i}", BuyEveryBar(), cash=50_000) for i in range(5)]

    one = go(timeline, *accounts(), workers=1)
    many = go(timeline, *accounts(), workers=8)
    assert one.outcomes == many.outcomes
    assert one.equity == many.equity


class ExplodingBroker:
    async def execute(self, order: Order) -> OrderOutcome:
        raise ConnectionError("broker down")

    def ledger(self, account_id: AccountId) -> Ledger:
        return Ledger(cash=0)


def test_a_broker_failure_is_raised_not_swallowed() -> None:
    order = MarketOrder("o1", "a1", "AAA", Side.BUY, 100, DAY0)

    async def attempt() -> None:
        async with AsyncioOrderQueue(ExplodingBroker(), workers=2) as queue:
            await queue.run_batch([order])

    with pytest.raises(RuntimeError, match="order execution failed"):
        asyncio.run(attempt())
