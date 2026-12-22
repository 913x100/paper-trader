import asyncio
import math
from datetime import datetime

import pytest

from paper_trader.broker import SimBroker, SimBrokerConfig
from paper_trader.domain import (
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
)

TS = datetime(2027, 1, 4)
NO_COSTS = SimBrokerConfig(slippage_bps=0, commission_bps=0, lot_size=100)


def bar(open: float = 10.0, high: float = 11.0, low: float = 9.0, close: float = 10.5) -> Bar:
    return Bar(symbol="AAA", ts=TS, open=open, high=high, low=low, close=close, volume=1_000)


def market(side: Side, qty: int, account: str = "a1") -> MarketOrder:
    return MarketOrder(id="o", account_id=account, symbol="AAA", side=side, qty=qty, created_at=TS)


def limit(side: Side, price: float, qty: int = 100) -> LimitOrder:
    return LimitOrder(
        id="o", account_id="a1", symbol="AAA", side=side, qty=qty, limit_price=price, created_at=TS
    )


def broker(cash: float = 10_000, config: SimBrokerConfig = NO_COSTS) -> SimBroker:
    b = SimBroker({"a1": cash, "a2": cash}, config)
    b.set_bars({"AAA": bar()})
    return b


def run(b: SimBroker, order: Order) -> OrderOutcome:
    return asyncio.run(b.execute(order))


def test_market_buy_fills_at_open_and_debits_cash() -> None:
    b = broker()
    outcome = run(b, market(Side.BUY, 300))
    assert isinstance(outcome, Fill)
    assert (outcome.price, outcome.qty) == (10.0, 300)
    assert b.ledger("a1").cash == 7_000
    assert b.ledger("a1").qty("AAA") == 300


def test_slippage_and_commission_work_against_the_trader() -> None:
    b = broker(config=SimBrokerConfig(slippage_bps=10, commission_bps=10, lot_size=100))
    outcome = run(b, market(Side.BUY, 100))
    assert isinstance(outcome, Fill)
    assert math.isclose(outcome.price, 10.01)
    assert math.isclose(outcome.commission, 1.001)


def test_qty_rounds_down_to_lot_size() -> None:
    outcome = run(broker(), market(Side.BUY, 250))
    assert isinstance(outcome, Fill)
    assert outcome.qty == 200


def test_qty_below_one_lot_is_rejected() -> None:
    outcome = run(broker(), market(Side.BUY, 99))
    assert isinstance(outcome, Rejection)
    assert outcome.reason is RejectReason.BELOW_LOT_SIZE


def test_symbol_without_a_bar_is_rejected() -> None:
    b = broker()
    b.set_bars({})
    outcome = run(b, market(Side.BUY, 100))
    assert isinstance(outcome, Rejection)
    assert outcome.reason is RejectReason.NO_MARKET_DATA


def test_buy_beyond_cash_is_rejected_and_leaves_ledger_untouched() -> None:
    b = broker(cash=500)
    outcome = run(b, market(Side.BUY, 100))
    assert isinstance(outcome, Rejection)
    assert outcome.reason is RejectReason.INSUFFICIENT_CASH
    assert b.ledger("a1").cash == 500


def test_selling_more_than_held_is_rejected() -> None:
    outcome = run(broker(), market(Side.SELL, 100))
    assert isinstance(outcome, Rejection)
    assert outcome.reason is RejectReason.INSUFFICIENT_POSITION


def test_round_trip_records_realized_pnl() -> None:
    b = broker()
    run(b, market(Side.BUY, 100))
    b.set_bars({"AAA": bar(open=12.0, high=12.5, low=11.5, close=12.0)})
    run(b, market(Side.SELL, 100))
    ledger = b.ledger("a1")
    assert ledger.realized_pnl == 200
    assert ledger.positions == {}
    assert ledger.cash == 10_200


@pytest.mark.parametrize(
    ("side", "limit_price", "expected"),
    [
        (Side.BUY, 9.5, 9.5),  # low touches the limit
        (Side.BUY, 10.5, 10.0),  # opens below the limit: fill at the better open
        (Side.SELL, 10.8, 10.8),  # high touches the limit
    ],
)
def test_limit_fills(side: Side, limit_price: float, expected: float) -> None:
    b = broker()
    if side is Side.SELL:
        run(b, market(Side.BUY, 100))
    outcome = run(b, limit(side, limit_price))
    assert isinstance(outcome, Fill)
    assert outcome.price == expected


def test_limit_not_reached_expires() -> None:
    outcome = run(broker(), limit(Side.BUY, 8.5))
    assert isinstance(outcome, Expiry)


def test_concurrent_orders_cannot_overspend_one_account() -> None:
    b = broker(cash=1_500)  # enough for one 100-share lot at 10.0, not two

    async def both() -> tuple[OrderOutcome, OrderOutcome]:
        return await asyncio.gather(
            b.execute(market(Side.BUY, 100)), b.execute(market(Side.BUY, 100))
        )

    outcomes = asyncio.run(both())
    assert sum(isinstance(o, Fill) for o in outcomes) == 1
    assert b.ledger("a1").cash == 500


def test_accounts_are_isolated() -> None:
    b = broker()
    run(b, market(Side.BUY, 100, account="a1"))
    assert b.ledger("a2").cash == 10_000
