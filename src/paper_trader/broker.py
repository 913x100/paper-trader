"""The broker boundary and a simulated broker that fills orders against bars.

The engine submits an order on bar t and the broker fills it on bar t+1, so a
strategy never trades on a price it could not have seen.

`SimBroker` owns each account's ledger, as a real broker owns the account:
the engine asks it for balances instead of keeping its own copy.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from paper_trader.domain import (
    AccountId,
    Bar,
    Expiry,
    Fill,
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


class Broker(Protocol):
    async def execute(self, order: Order) -> OrderOutcome: ...

    def ledger(self, account_id: AccountId) -> Ledger: ...


@dataclass(frozen=True, slots=True)
class SimBrokerConfig:
    slippage_bps: float = 5.0
    commission_bps: float = 10.0
    min_commission: float = 0.0
    lot_size: int = 100


class SimBroker:
    def __init__(self, cash_by_account: dict[AccountId, float], config: SimBrokerConfig) -> None:
        self._config = config
        self._ledgers = {acct: Ledger(cash=cash) for acct, cash in cash_by_account.items()}
        self._bars: dict[Symbol, Bar] = {}

    def set_bars(self, bars: dict[Symbol, Bar]) -> None:
        """Advance the simulated market: orders executed next fill against these bars."""
        self._bars = bars

    def ledger(self, account_id: AccountId) -> Ledger:
        return self._ledgers[account_id]

    async def execute(self, order: Order) -> OrderOutcome:
        # No await between the checks and `ledger.apply`, so two orders for the same
        # account running as concurrent asyncio tasks can't both spend the same cash.
        bar = self._bars.get(order.symbol)
        if bar is None:
            return Rejection(order, RejectReason.NO_MARKET_DATA, order.created_at)

        qty = order.qty - order.qty % self._config.lot_size
        if qty == 0:
            return Rejection(order, RejectReason.BELOW_LOT_SIZE, bar.ts)

        match order:
            case MarketOrder():
                price = self._with_slippage(bar.open, order.side)
            case LimitOrder():
                limit_price = _limit_fill_price(order, bar)
                if limit_price is None:
                    return Expiry(order, bar.ts)
                price = limit_price

        ledger = self._ledgers[order.account_id]
        commission = max(
            price * qty * self._config.commission_bps / 10_000, self._config.min_commission
        )
        if order.side is Side.BUY and price * qty + commission > ledger.cash:
            return Rejection(order, RejectReason.INSUFFICIENT_CASH, bar.ts)
        if order.side is Side.SELL and qty > ledger.qty(order.symbol):
            return Rejection(order, RejectReason.INSUFFICIENT_POSITION, bar.ts)

        fill = Fill(order=order, price=price, qty=qty, commission=commission, ts=bar.ts)
        ledger.apply(fill)
        return fill

    def _with_slippage(self, price: float, side: Side) -> float:
        sign = 1 if side is Side.BUY else -1
        return price * (1 + sign * self._config.slippage_bps / 10_000)


def _limit_fill_price(order: LimitOrder, bar: Bar) -> float | None:
    """Fill at the limit, or at the open if the bar gaps through the limit."""
    if order.side is Side.BUY:
        return min(bar.open, order.limit_price) if bar.low <= order.limit_price else None
    return max(bar.open, order.limit_price) if bar.high >= order.limit_price else None
