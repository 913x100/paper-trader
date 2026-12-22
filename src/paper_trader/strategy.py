"""What a strategy sees each bar, and what it may ask for in return."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from paper_trader.domain import Bar, Side, Symbol


@dataclass(frozen=True, slots=True)
class Intent:
    """A request to trade. The engine turns it into an order, or rejects it."""

    symbol: Symbol
    side: Side
    qty: int
    limit_price: float | None = None


@dataclass(frozen=True, slots=True)
class StrategyContext:
    history: Mapping[Symbol, Sequence[Bar]]
    """Bars up to and including the current one, oldest first."""
    positions: Mapping[Symbol, int]
    cash: float


class Strategy(Protocol):
    def on_bar(self, ctx: StrategyContext) -> Sequence[Intent]: ...
