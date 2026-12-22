"""Cash and positions for one account, changed only by applying fills.

Long-only: a sell can never take a position below zero.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from paper_trader.domain import Fill, Side, Symbol


@dataclass(slots=True)
class Position:
    qty: int
    avg_cost: float


@dataclass(slots=True)
class Ledger:
    cash: float
    positions: dict[Symbol, Position] = field(default_factory=dict[Symbol, Position])
    realized_pnl: float = 0.0

    def qty(self, symbol: Symbol) -> int:
        pos = self.positions.get(symbol)
        return pos.qty if pos else 0

    def apply(self, fill: Fill) -> None:
        symbol = fill.order.symbol
        if fill.order.side is Side.BUY:
            self.cash -= fill.notional + fill.commission
            pos = self.positions.get(symbol)
            if pos is None:
                self.positions[symbol] = Position(qty=fill.qty, avg_cost=fill.price)
            else:
                total = pos.qty + fill.qty
                pos.avg_cost = (pos.avg_cost * pos.qty + fill.notional) / total
                pos.qty = total
            return

        pos = self.positions.get(symbol)
        if pos is None or pos.qty < fill.qty:
            raise ValueError(f"cannot sell {fill.qty} {symbol}: holding {self.qty(symbol)}")
        self.cash += fill.notional - fill.commission
        self.realized_pnl += (fill.price - pos.avg_cost) * fill.qty - fill.commission
        pos.qty -= fill.qty
        if pos.qty == 0:
            del self.positions[symbol]
