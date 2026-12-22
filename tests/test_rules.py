from collections.abc import Callable, Sequence
from datetime import datetime, timedelta

import pytest

from paper_trader.domain import Bar
from paper_trader.rules import Breakout, Signal, SmaCross

DAY0 = datetime(2027, 1, 4)


def bars(closes: Sequence[float], spread: float = 0.0) -> list[Bar]:
    return [
        Bar("AAA", DAY0 + timedelta(days=i), c, c + spread, c - spread, c, 1_000)
        for i, c in enumerate(closes)
    ]


def test_sma_needs_slow_plus_one_bars() -> None:
    assert SmaCross(2, 4).signal(bars([10] * 4)) is None


def test_sma_enters_on_the_cross_above() -> None:
    assert SmaCross(2, 4).signal(bars([10] * 5 + [12])) is Signal.ENTER


def test_sma_exits_on_the_cross_below() -> None:
    assert SmaCross(2, 4).signal(bars([10] * 5 + [8])) is Signal.EXIT


def test_sma_is_quiet_while_trend_continues() -> None:
    assert SmaCross(2, 4).signal(bars([10, 11, 12, 13, 14, 15])) is None


def test_breakout_enters_above_prior_highs() -> None:
    assert Breakout(3, 2).signal(bars([10, 10, 10, 11], spread=0.5)) is Signal.ENTER


def test_breakout_exits_below_prior_lows() -> None:
    assert Breakout(3, 2).signal(bars([10, 10, 10, 9], spread=0.5)) is Signal.EXIT


def test_breakout_is_quiet_inside_the_channel() -> None:
    assert Breakout(3, 2).signal(bars([10, 10, 10, 10.2], spread=0.5)) is None


@pytest.mark.parametrize("make", [lambda: SmaCross(5, 5), lambda: Breakout(0, 2)])
def test_invalid_parameters_are_rejected(make: Callable[[], object]) -> None:
    with pytest.raises(ValueError):
        make()
