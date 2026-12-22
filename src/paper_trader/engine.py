"""Replays a timeline through every account's strategy and the broker.

Each step:
  1. advance the broker to this bar and execute the orders created last step,
     through the order queue's worker pool, waiting until all have resolved;
  2. record each account's equity at this bar's close;
  3. ask each strategy for intents, apply risk limits, and queue orders for the
     next step.

Waiting for the whole batch before moving on keeps a run deterministic even
though the workers execute orders concurrently.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from types import TracebackType
from typing import Protocol, Self

from paper_trader.broker import Broker, SimBroker, SimBrokerConfig
from paper_trader.data import Snapshot, Timeline
from paper_trader.domain import (
    AccountId,
    Bar,
    LimitOrder,
    MarketOrder,
    Order,
    OrderOutcome,
    Rejection,
    RejectReason,
    Side,
    Symbol,
)
from paper_trader.ledger import Ledger
from paper_trader.strategy import Holding, Intent, Strategy, StrategyContext


class OrderQueue(Protocol):
    async def run_batch(self, orders: Sequence[Order]) -> list[OrderOutcome]:
        """Execute every order; return outcomes in the same order as `orders`."""
        ...


class AsyncioOrderQueue:
    """A fixed pool of asyncio worker tasks pulling orders from a shared queue."""

    def __init__(self, broker: Broker, workers: int = 4) -> None:
        self._broker = broker
        self._worker_count = workers
        self._queue: asyncio.Queue[tuple[int, Order, list[_Slot]]] = asyncio.Queue()
        self._workers: list[asyncio.Task[None]] = []

    async def __aenter__(self) -> Self:
        self._workers = [asyncio.create_task(self._work()) for _ in range(self._worker_count)]
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        for worker in self._workers:
            worker.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)

    async def run_batch(self, orders: Sequence[Order]) -> list[OrderOutcome]:
        results: list[_Slot] = [None] * len(orders)
        for i, order in enumerate(orders):
            self._queue.put_nowait((i, order, results))
        await self._queue.join()
        outcomes: list[OrderOutcome] = []
        for r in results:
            if r is None or isinstance(r, Exception):
                raise RuntimeError("order execution failed") from r
            outcomes.append(r)
        return outcomes

    async def _work(self) -> None:
        while True:
            i, order, results = await self._queue.get()
            try:
                results[i] = await self._broker.execute(order)
            except Exception as e:  # surfaced by run_batch; the worker keeps serving
                results[i] = e
            finally:
                self._queue.task_done()


type _Slot = OrderOutcome | Exception | None


@dataclass(frozen=True, slots=True)
class AccountConfig:
    id: AccountId
    strategy: Strategy
    cash: float
    max_positions: int = 5


@dataclass(frozen=True, slots=True)
class EquityPoint:
    ts: datetime
    equity: float


@dataclass(slots=True)
class RunResult:
    outcomes: list[OrderOutcome] = field(default_factory=list[OrderOutcome])
    equity: dict[AccountId, list[EquityPoint]] = field(
        default_factory=dict[AccountId, list[EquityPoint]]
    )
    ledgers: dict[AccountId, Ledger] = field(default_factory=dict[AccountId, Ledger])


async def run(
    timeline: Timeline,
    accounts: Sequence[AccountConfig],
    broker_config: SimBrokerConfig | None = None,
    workers: int = 4,
) -> RunResult:
    broker = SimBroker({a.id: a.cash for a in accounts}, broker_config or SimBrokerConfig())
    result = RunResult(equity={a.id: [] for a in accounts})
    history: dict[Symbol, list[Bar]] = {}
    last_close: dict[Symbol, float] = {}
    pending: list[Order] = []
    order_seq = 0

    async with AsyncioOrderQueue(broker, workers) as queue:
        for snapshot in timeline:
            if not snapshot:
                continue
            broker.set_bars(snapshot)
            result.outcomes += await queue.run_batch(pending)
            pending = []

            for symbol, bar in snapshot.items():
                history.setdefault(symbol, []).append(bar)
                last_close[symbol] = bar.close

            for account in accounts:
                ledger = broker.ledger(account.id)
                result.equity[account.id].append(
                    EquityPoint(_snapshot_ts(snapshot), _equity(ledger, last_close))
                )
                ctx = StrategyContext(
                    history=history,
                    positions={s: Holding(p.qty, p.avg_cost) for s, p in ledger.positions.items()},
                    cash=ledger.cash,
                )
                open_slots = account.max_positions - len(ledger.positions)
                for intent in account.strategy.on_bar(ctx):
                    order_seq += 1
                    order = _to_order(intent, account.id, f"{account.id}-{order_seq}", snapshot)
                    opens_position = intent.side is Side.BUY and intent.symbol not in ctx.positions
                    if opens_position and open_slots <= 0:
                        result.outcomes.append(
                            Rejection(order, RejectReason.RISK_LIMIT, order.created_at)
                        )
                        continue
                    open_slots -= opens_position
                    pending.append(order)

    # Orders created on the last bar have no next bar to fill against; they are dropped.
    result.ledgers = {a.id: broker.ledger(a.id) for a in accounts}
    return result


def _to_order(intent: Intent, account_id: AccountId, order_id: str, snapshot: Snapshot) -> Order:
    ts = _snapshot_ts(snapshot)
    if intent.limit_price is None:
        return MarketOrder(
            order_id, account_id, intent.symbol, intent.side, intent.qty, ts, intent.tag
        )
    return LimitOrder(
        order_id,
        account_id,
        intent.symbol,
        intent.side,
        intent.qty,
        intent.limit_price,
        ts,
        intent.tag,
    )


def _snapshot_ts(snapshot: Snapshot) -> datetime:
    return max(bar.ts for bar in snapshot.values())


def _equity(ledger: Ledger, last_close: dict[Symbol, float]) -> float:
    return ledger.cash + sum(p.qty * last_close[s] for s, p in ledger.positions.items())
