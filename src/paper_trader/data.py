"""Price data as a timeline: one `{symbol: Bar}` snapshot per trading step.

A symbol may be missing from a step (no trade that day); the broker rejects
orders for it on that step with NO_MARKET_DATA.
"""

from __future__ import annotations

import csv
import math
import random
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path

from paper_trader.domain import Bar, Symbol

type Snapshot = dict[Symbol, Bar]
type Timeline = list[Snapshot]


def synthetic(
    symbols: Sequence[Symbol],
    steps: int,
    *,
    seed: int = 0,
    start: datetime = datetime(2027, 1, 4),
    start_price: float = 50.0,
    drift: float = 0.05,
    volatility: float = 0.3,
) -> Timeline:
    """Daily bars from geometric Brownian motion; the same seed gives the same bars."""
    rng = random.Random(seed)
    dt = 1 / 252
    closes = dict.fromkeys(symbols, start_price)
    timeline: Timeline = []
    for ts in _weekdays(start, steps):
        snapshot: Snapshot = {}
        for symbol in symbols:
            open_ = closes[symbol]
            shock = rng.gauss(0, 1)
            close = open_ * math.exp(
                (drift - volatility**2 / 2) * dt + volatility * dt**0.5 * shock
            )
            wick = volatility * dt**0.5 / 2
            snapshot[symbol] = Bar(
                symbol=symbol,
                ts=ts,
                open=round(open_, 2),
                high=round(max(open_, close) * (1 + abs(rng.gauss(0, wick))), 2),
                low=round(min(open_, close) * (1 - abs(rng.gauss(0, wick))), 2),
                close=round(close, 2),
                volume=rng.randint(10_000, 1_000_000),
            )
            closes[symbol] = close
        timeline.append(snapshot)
    return timeline


def load_csv(path: Path) -> Timeline:
    """Read `ts,symbol,open,high,low,close,volume` rows (ISO timestamps, any order)."""
    by_ts: dict[datetime, Snapshot] = {}
    with path.open(newline="") as f:
        for line_no, row in enumerate(csv.DictReader(f), start=2):
            try:
                bar = Bar(
                    symbol=row["symbol"],
                    ts=datetime.fromisoformat(row["ts"]),
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    volume=int(row["volume"]),
                )
            except (KeyError, ValueError) as e:
                raise ValueError(f"{path}:{line_no}: {e}") from e
            by_ts.setdefault(bar.ts, {})[bar.symbol] = bar
    return [by_ts[ts] for ts in sorted(by_ts)]


def _weekdays(start: datetime, count: int) -> list[datetime]:
    days: list[datetime] = []
    day = start
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days
