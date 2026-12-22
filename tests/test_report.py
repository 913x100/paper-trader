import math
from datetime import datetime, timedelta

from paper_trader.domain import Fill, MarketOrder, Rejection, RejectReason, Side
from paper_trader.engine import EquityPoint, RunResult
from paper_trader.ledger import Ledger
from paper_trader.report import build

DAY0 = datetime(2027, 1, 4)


def curve(*equities: float) -> list[EquityPoint]:
    return [EquityPoint(DAY0 + timedelta(days=i), e) for i, e in enumerate(equities)]


def fill(side: Side, price: float, tag: str = "", qty: int = 100) -> Fill:
    order = MarketOrder("o", "a1", "AAA", side, qty, DAY0, tag)
    return Fill(order, price, qty, commission=0.0, ts=DAY0)


def test_account_with_no_activity_reports_zeros() -> None:
    result = RunResult(equity={"a1": []}, ledgers={"a1": Ledger(cash=1_000)})
    [r] = build(result, {"a1": 1_000})
    assert (r.total_return, r.max_drawdown, r.closed_trades, r.open_positions) == (0, 0, 0, 0)
    assert r.win_rate is None


def test_max_drawdown_is_the_worst_peak_to_trough_fall() -> None:
    result = RunResult(equity={"a1": curve(100, 120, 90, 130, 117)}, ledgers={"a1": Ledger(0)})
    [r] = build(result, {"a1": 100})
    assert math.isclose(r.max_drawdown, 0.25)  # 120 -> 90
    assert math.isclose(r.total_return, 0.17)


def test_trades_wins_and_exit_reasons() -> None:
    outcomes = [
        fill(Side.BUY, 10.0, "entry"),
        fill(Side.SELL, 12.0, "signal"),  # +200
        fill(Side.BUY, 10.0, "entry"),
        fill(Side.SELL, 9.0, "stop_loss"),  # -100
        Rejection(
            MarketOrder("r", "a1", "BBB", Side.BUY, 100, DAY0), RejectReason.RISK_LIMIT, DAY0
        ),
    ]
    result = RunResult(
        outcomes=list(outcomes), equity={"a1": curve(10_000)}, ledgers={"a1": Ledger(0)}
    )
    [r] = build(result, {"a1": 10_000})
    assert (r.closed_trades, r.winning_trades, r.win_rate) == (2, 1, 0.5)
    assert r.exits == {"signal": 1, "stop_loss": 1}
    assert r.rejections == {"risk_limit": 1}
