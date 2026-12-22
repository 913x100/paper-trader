"""A strategy that tracks each symbol through a small state machine.

    Flat --enter--> PendingEntry --filled--> Open --exit--> PendingExit --filled--> Flat
                        |  not filled                          |  not filled
                        v                                      v
                       Flat                                   Open

A position found while Flat (opened outside the strategy) is adopted as Open.

The strategy never sees order outcomes directly. It learns them from the
next bar's positions: a symbol that appears after PendingEntry was filled; one
that is still held after PendingExit was not.

Exit checks run in a fixed order: stop-loss, trailing stop, time stop, then
the rule's own exit signal. The first that fires tags the sell order.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from paper_trader.domain import Bar, Side, Symbol
from paper_trader.rules import Rule, Signal
from paper_trader.strategy import Holding, Intent, StrategyContext


class ExitReason(StrEnum):
    STOP_LOSS = "stop_loss"
    TRAILING_STOP = "trailing_stop"
    TIME_STOP = "time_stop"
    SIGNAL = "signal"


ENTRY_TAG = "entry"


@dataclass(frozen=True, slots=True)
class Flat:
    pass


@dataclass(frozen=True, slots=True)
class PendingEntry:
    pass


@dataclass(frozen=True, slots=True)
class Open:
    entry_price: float
    opened_at: int
    """Index of the bar on which the fill was first seen."""
    peak: float


@dataclass(frozen=True, slots=True)
class PendingExit:
    position: Open


type State = Flat | PendingEntry | Open | PendingExit


@dataclass(frozen=True, slots=True)
class Exits:
    stop_loss: float | None = 0.05
    """Exit when the close falls this fraction below the entry price."""
    trailing_stop: float | None = 0.10
    """Exit when the close falls this fraction below the highest close since entry."""
    max_bars: int | None = 20
    """Exit after holding this many bars."""


class RuleStrategy:
    def __init__(
        self,
        rule: Rule,
        symbols: Sequence[Symbol],
        *,
        exits: Exits | None = None,
        allocation: float = 0.2,
    ) -> None:
        if not 0 < allocation <= 1:
            raise ValueError("allocation must be in (0, 1]")
        self._rule = rule
        self._symbols = list(symbols)
        self._exits = exits or Exits()
        self._allocation = allocation
        self.states: dict[Symbol, State] = dict.fromkeys(self._symbols, Flat())

    def on_bar(self, ctx: StrategyContext) -> Sequence[Intent]:
        intents: list[Intent] = []
        for symbol in self._symbols:
            bars = ctx.history.get(symbol)
            if not bars:
                continue
            state = _observe(self.states[symbol], ctx.positions.get(symbol), len(bars) - 1)
            state, intent = self._decide(state, symbol, ctx)
            self.states[symbol] = state
            if intent is not None:
                intents.append(intent)
        return intents

    def _decide(
        self, state: Flat | Open, symbol: Symbol, ctx: StrategyContext
    ) -> tuple[State, Intent | None]:
        bars = ctx.history[symbol]
        close = bars[-1].close
        match state:
            case Flat():
                if self._rule.signal(bars) is not Signal.ENTER:
                    return state, None
                qty = int(ctx.cash * self._allocation // close)
                if qty <= 0:
                    return state, None
                return PendingEntry(), Intent(symbol, Side.BUY, qty, tag=ENTRY_TAG)
            case Open():
                state = replace(state, peak=max(state.peak, close))
                reason = self._exit_reason(state, bars)
                if reason is None:
                    return state, None
                held = ctx.positions[symbol].qty
                return PendingExit(state), Intent(symbol, Side.SELL, held, tag=reason)

    def _exit_reason(self, pos: Open, bars: Sequence[Bar]) -> ExitReason | None:
        ex = self._exits
        close, index = bars[-1].close, len(bars) - 1
        if ex.stop_loss is not None and close <= pos.entry_price * (1 - ex.stop_loss):
            return ExitReason.STOP_LOSS
        if ex.trailing_stop is not None and close <= pos.peak * (1 - ex.trailing_stop):
            return ExitReason.TRAILING_STOP
        if ex.max_bars is not None and index - pos.opened_at >= ex.max_bars:
            return ExitReason.TIME_STOP
        if self._rule.signal(bars) is Signal.EXIT:
            return ExitReason.SIGNAL
        return None


def _observe(state: State, holding: Holding | None, index: int) -> Flat | Open:
    """Resolve last bar's pending order from what the account holds now."""
    match state:
        case PendingEntry():
            return Flat() if holding is None else _adopt(holding, index)  # None: rejected/expired
        case PendingExit(position=pos):
            return Flat() if holding is None else pos
        case Open():
            return state if holding is not None else Flat()  # sold outside the strategy
        case Flat():
            return state if holding is None else _adopt(holding, index)


def _adopt(holding: Holding, index: int) -> Open:
    return Open(entry_price=holding.avg_cost, opened_at=index, peak=holding.avg_cost)
