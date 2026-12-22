from datetime import datetime

import pytest

from paper_trader.domain import Bar, Fill, LimitOrder, MarketOrder, Side

TS = datetime(2027, 1, 4, 10, 0)


def make_bar(**overrides: float) -> Bar:
    fields: dict[str, float] = {"open": 10.0, "high": 11.0, "low": 9.0, "close": 10.5}
    fields.update(overrides)
    return Bar(symbol="AAA", ts=TS, volume=1_000, **fields)


def test_valid_bar() -> None:
    assert make_bar().close == 10.5


@pytest.mark.parametrize(
    "overrides",
    [
        {"low": 10.2},  # open below low
        {"high": 10.4},  # close above high
        {"open": 0.0, "low": 0.0},  # non-positive price
    ],
)
def test_bar_rejects_inconsistent_prices(overrides: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        make_bar(**overrides)


def test_order_rejects_non_positive_qty() -> None:
    with pytest.raises(ValueError, match="qty"):
        MarketOrder(id="o1", account_id="a1", symbol="AAA", side=Side.BUY, qty=0, created_at=TS)


def test_limit_order_rejects_non_positive_price() -> None:
    with pytest.raises(ValueError, match="limit_price"):
        LimitOrder(
            id="o1",
            account_id="a1",
            symbol="AAA",
            side=Side.BUY,
            qty=100,
            limit_price=0.0,
            created_at=TS,
        )


def test_fill_notional() -> None:
    order = MarketOrder(
        id="o1", account_id="a1", symbol="AAA", side=Side.BUY, qty=200, created_at=TS
    )
    fill = Fill(order=order, price=10.25, qty=200, commission=1.0, ts=TS)
    assert fill.notional == 2050.0
