"""Per-account statistics computed from a run's outcomes and equity curve."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from paper_trader.domain import AccountId, Fill, Rejection, Side
from paper_trader.engine import EquityPoint, RunResult
from paper_trader.ledger import Ledger


@dataclass(frozen=True, slots=True)
class AccountReport:
    account_id: AccountId
    start_equity: float
    end_equity: float
    max_drawdown: float
    """Largest peak-to-trough fall of the equity curve, as a fraction of the peak."""
    closed_trades: int
    winning_trades: int
    exits: Counter[str]
    rejections: Counter[str]
    open_positions: int

    @property
    def total_return(self) -> float:
        return self.end_equity / self.start_equity - 1 if self.start_equity else 0.0

    @property
    def win_rate(self) -> float | None:
        return self.winning_trades / self.closed_trades if self.closed_trades else None


def build(result: RunResult, starting_cash: dict[AccountId, float]) -> list[AccountReport]:
    reports: list[AccountReport] = []
    for account_id, cash in starting_cash.items():
        curve = result.equity.get(account_id, [])
        fills = [
            o for o in result.outcomes if isinstance(o, Fill) and o.order.account_id == account_id
        ]
        rejections = Counter(
            o.reason.value
            for o in result.outcomes
            if isinstance(o, Rejection) and o.order.account_id == account_id
        )
        trade_pnls = _closed_trade_pnls(fills, cash)
        reports.append(
            AccountReport(
                account_id=account_id,
                start_equity=cash,
                end_equity=curve[-1].equity if curve else cash,
                max_drawdown=_max_drawdown(curve),
                closed_trades=len(trade_pnls),
                winning_trades=sum(pnl > 0 for pnl in trade_pnls),
                exits=Counter(f.order.tag for f in fills if f.order.side is Side.SELL),
                rejections=rejections,
                open_positions=len(result.ledgers[account_id].positions)
                if account_id in result.ledgers
                else 0,
            )
        )
    return reports


def _closed_trade_pnls(fills: Sequence[Fill], cash: float) -> list[float]:
    """Replay the fills through a fresh ledger; each sell's realized PnL is one trade."""
    ledger = Ledger(cash=cash)
    pnls: list[float] = []
    for fill in fills:
        before = ledger.realized_pnl
        ledger.apply(fill)
        if fill.order.side is Side.SELL:
            pnls.append(ledger.realized_pnl - before)
    return pnls


def _max_drawdown(curve: Sequence[EquityPoint]) -> float:
    peak = 0.0
    worst = 0.0
    for point in curve:
        peak = max(peak, point.equity)
        if peak > 0:
            worst = max(worst, 1 - point.equity / peak)
    return worst
