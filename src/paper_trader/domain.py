"""Core market and order types shared by every other module.

Orders are a union of `MarketOrder | LimitOrder` instead of one class with an
optional limit price, so a limit order without a price can't be built.
Every order ends in exactly one `OrderOutcome`: `Fill`, `Rejection` or `Expiry`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

type AccountId = str
type OrderId = str
type Symbol = str


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"


@dataclass(frozen=True, slots=True)
class Bar:
    """One OHLCV candle. Invalid candles fail at construction, not deep in a fill."""

    symbol: Symbol
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int

    def __post_init__(self) -> None:
        if min(self.open, self.high, self.low, self.close) <= 0:
            raise ValueError(f"{self.symbol} @ {self.ts}: prices must be positive")
        if self.low > min(self.open, self.close) or self.high < max(self.open, self.close):
            raise ValueError(f"{self.symbol} @ {self.ts}: open/close outside [low, high]")
        if self.volume < 0:
            raise ValueError(f"{self.symbol} @ {self.ts}: volume must be non-negative")


@dataclass(frozen=True, slots=True)
class MarketOrder:
    id: OrderId
    account_id: AccountId
    symbol: Symbol
    side: Side
    qty: int
    created_at: datetime
    tag: str = ""

    def __post_init__(self) -> None:
        _check_qty(self.qty)


@dataclass(frozen=True, slots=True)
class LimitOrder:
    id: OrderId
    account_id: AccountId
    symbol: Symbol
    side: Side
    qty: int
    limit_price: float
    created_at: datetime
    tag: str = ""

    def __post_init__(self) -> None:
        _check_qty(self.qty)
        if self.limit_price <= 0:
            raise ValueError("limit_price must be positive")


type Order = MarketOrder | LimitOrder


def _check_qty(qty: int) -> None:
    if qty <= 0:
        raise ValueError("qty must be positive")


class RejectReason(StrEnum):
    INSUFFICIENT_CASH = "insufficient_cash"
    INSUFFICIENT_POSITION = "insufficient_position"
    RISK_LIMIT = "risk_limit"
    BELOW_LOT_SIZE = "below_lot_size"
    NO_MARKET_DATA = "no_market_data"


@dataclass(frozen=True, slots=True)
class Fill:
    order: Order
    price: float
    qty: int
    commission: float
    ts: datetime

    @property
    def notional(self) -> float:
        return self.price * self.qty


@dataclass(frozen=True, slots=True)
class Rejection:
    order: Order
    reason: RejectReason
    ts: datetime


@dataclass(frozen=True, slots=True)
class Expiry:
    """A limit order whose price was not reached during its one-bar lifetime."""

    order: LimitOrder
    ts: datetime


type OrderOutcome = Fill | Rejection | Expiry
