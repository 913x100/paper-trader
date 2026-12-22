"""Entry/exit rules: pure functions of a symbol's bar history.

A rule only says *when*; sizing, risk exits and order bookkeeping live in
`signals.RuleStrategy`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from paper_trader.domain import Bar


class Signal(StrEnum):
    ENTER = "enter"
    EXIT = "exit"


class Rule(Protocol):
    def signal(self, bars: Sequence[Bar]) -> Signal | None: ...


@dataclass(frozen=True, slots=True)
class SmaCross:
    """Enter when the fast moving average crosses above the slow one; exit on the cross below."""

    fast: int = 10
    slow: int = 30

    def __post_init__(self) -> None:
        if not 0 < self.fast < self.slow:
            raise ValueError("need 0 < fast < slow")

    def signal(self, bars: Sequence[Bar]) -> Signal | None:
        if len(bars) <= self.slow:
            return None
        closes = [b.close for b in bars[-(self.slow + 1) :]]
        before = _mean(closes[-self.fast - 1 : -1]) - _mean(closes[:-1])
        now = _mean(closes[-self.fast :]) - _mean(closes[1:])
        if before <= 0 < now:
            return Signal.ENTER
        if before >= 0 > now:
            return Signal.EXIT
        return None


@dataclass(frozen=True, slots=True)
class Breakout:
    """Enter on a close above the prior `entry_lookback` highs; exit below the prior
    `exit_lookback` lows (a Donchian channel)."""

    entry_lookback: int = 20
    exit_lookback: int = 10

    def __post_init__(self) -> None:
        if self.entry_lookback <= 0 or self.exit_lookback <= 0:
            raise ValueError("lookbacks must be positive")

    def signal(self, bars: Sequence[Bar]) -> Signal | None:
        if len(bars) <= max(self.entry_lookback, self.exit_lookback):
            return None
        close = bars[-1].close
        if close > max(b.high for b in bars[-self.entry_lookback - 1 : -1]):
            return Signal.ENTER
        if close < min(b.low for b in bars[-self.exit_lookback - 1 : -1]):
            return Signal.EXIT
        return None


def _mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)
