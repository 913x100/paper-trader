import asyncio
from collections.abc import Sequence
from datetime import datetime, timedelta

from paper_trader.broker import SimBrokerConfig
from paper_trader.data import synthetic
from paper_trader.domain import Bar, Fill, Side
from paper_trader.engine import AccountConfig, run
from paper_trader.rules import Breakout, Signal, SmaCross
from paper_trader.signals import (
    ENTRY_TAG,
    ExitReason,
    Exits,
    Flat,
    Open,
    PendingEntry,
    PendingExit,
    RuleStrategy,
)
from paper_trader.strategy import Holding, Intent, StrategyContext

DAY0 = datetime(2027, 1, 4)
NO_EXITS = Exits(stop_loss=None, trailing_stop=None, max_bars=None)


class Scripted:
    """A rule that replays a fixed list of signals, one per call."""

    def __init__(self, *signals: Signal | None) -> None:
        self._signals = list(signals)

    def signal(self, bars: Sequence[Bar]) -> Signal | None:
        return self._signals.pop(0) if self._signals else None


class Driver:
    """Feeds a RuleStrategy one close at a time, holding whatever it bought at `fill_price`."""

    def __init__(self, strategy: RuleStrategy, cash: float = 10_000) -> None:
        self.strategy = strategy
        self.cash = cash
        self.history: list[Bar] = []
        self.holding: Holding | None = None

    def step(self, close: float) -> list[Intent]:
        i = len(self.history)
        self.history.append(Bar("AAA", DAY0 + timedelta(days=i), close, close, close, close, 1))
        positions = {"AAA": self.holding} if self.holding else {}
        ctx = StrategyContext(history={"AAA": self.history}, positions=positions, cash=self.cash)
        return list(self.strategy.on_bar(ctx))

    @property
    def state(self) -> object:
        return self.strategy.states["AAA"]


def strategy(*signals: Signal | None, exits: Exits = NO_EXITS) -> RuleStrategy:
    return RuleStrategy(Scripted(*signals), ["AAA"], exits=exits, allocation=0.5)


def test_enter_sizes_by_allocation_and_waits_for_the_fill() -> None:
    d = Driver(strategy(Signal.ENTER))
    [intent] = d.step(10.0)
    assert intent == Intent("AAA", Side.BUY, 500, tag=ENTRY_TAG)
    assert d.state == PendingEntry()


def test_fill_seen_on_next_bar_opens_the_position() -> None:
    d = Driver(strategy(Signal.ENTER))
    d.step(10.0)
    d.holding = Holding(500, 10.0)
    assert d.step(10.5) == []
    assert d.state == Open(entry_price=10.0, opened_at=1, peak=10.5)


def test_unfilled_entry_returns_to_flat() -> None:
    d = Driver(strategy(Signal.ENTER))
    d.step(10.0)
    d.step(10.0)  # still holding nothing: the order was rejected or expired
    assert d.state == Flat()


def test_entry_too_small_for_one_share_is_skipped() -> None:
    d = Driver(strategy(Signal.ENTER), cash=1.0)
    assert d.step(10.0) == []
    assert d.state == Flat()


def opened(exits: Exits, *later: Signal | None) -> Driver:
    d = Driver(strategy(Signal.ENTER, None, *later, exits=exits))
    d.step(10.0)
    d.holding = Holding(500, 10.0)
    d.step(10.0)
    return d


def test_stop_loss_sells_everything_with_its_reason() -> None:
    d = opened(Exits(stop_loss=0.05, trailing_stop=None, max_bars=None))
    assert d.step(9.6) == []
    [intent] = d.step(9.5)
    assert intent == Intent("AAA", Side.SELL, 500, tag=ExitReason.STOP_LOSS)
    assert isinstance(d.state, PendingExit)


def test_trailing_stop_follows_the_peak() -> None:
    d = opened(Exits(stop_loss=0.05, trailing_stop=0.10, max_bars=None))
    d.step(12.0)
    assert d.step(10.9) == []  # 9.2% off the peak, still above the 5% stop on entry
    [intent] = d.step(10.8)  # 10% off the 12.0 peak
    assert intent.tag == ExitReason.TRAILING_STOP


def test_time_stop_after_max_bars() -> None:
    d = opened(Exits(stop_loss=None, trailing_stop=None, max_bars=3))
    assert d.step(10.0) == []
    assert d.step(10.0) == []
    [intent] = d.step(10.0)
    assert intent.tag == ExitReason.TIME_STOP


def test_rule_exit_signal() -> None:
    d = opened(NO_EXITS, Signal.EXIT)
    [intent] = d.step(10.0)
    assert intent.tag == ExitReason.SIGNAL


def test_filled_exit_returns_to_flat() -> None:
    d = opened(NO_EXITS, Signal.EXIT)
    d.step(10.0)
    d.holding = None
    d.step(10.0)
    assert d.state == Flat()


def test_unfilled_exit_is_retried() -> None:
    d = opened(Exits(stop_loss=0.05, trailing_stop=None, max_bars=None))
    d.step(9.0)
    [retry] = d.step(9.0)  # still holding: the sell didn't fill, the stop still applies
    assert retry.tag == ExitReason.STOP_LOSS


def test_no_history_means_no_intents() -> None:
    s = strategy(Signal.ENTER)
    assert s.on_bar(StrategyContext(history={}, positions={}, cash=10_000)) == []


def test_full_run_tags_every_order() -> None:
    timeline = synthetic(["AAA", "BBB", "CCC"], 250, seed=11)
    accounts = [
        AccountConfig("sma", RuleStrategy(SmaCross(5, 20), ["AAA", "BBB", "CCC"]), cash=100_000),
        AccountConfig("brk", RuleStrategy(Breakout(20, 10), ["AAA", "BBB", "CCC"]), cash=100_000),
    ]
    result = asyncio.run(run(timeline, accounts, SimBrokerConfig()))
    fills = [o for o in result.outcomes if isinstance(o, Fill)]
    assert fills, "expected some trades over 250 bars"
    valid_tags = {ENTRY_TAG, *ExitReason}
    assert all(f.order.tag in valid_tags for f in fills)
    assert all(f.order.side is Side.BUY for f in fills if f.order.tag == ENTRY_TAG)
