"""Load a run from YAML. All validation of user input happens here, with messages
that name the offending key, so the rest of the code can trust its inputs.

    seed: 7
    data:
      synthetic: {symbols: [AAA, BBB], steps: 250}   # or: csv: path/to/bars.csv
    broker: {slippage_bps: 5, commission_bps: 10, lot_size: 100}
    workers: 4
    accounts:
      - id: trend
        cash: 100000
        max_positions: 3
        rule: {type: sma_cross, fast: 10, slow: 30}
        allocation: 0.2
        exits: {stop_loss: 0.05, trailing_stop: 0.1, max_bars: 20}
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

from paper_trader import data
from paper_trader.broker import SimBrokerConfig
from paper_trader.data import Timeline
from paper_trader.domain import Symbol
from paper_trader.engine import AccountConfig
from paper_trader.rules import Breakout, Rule, SmaCross
from paper_trader.signals import Exits, RuleStrategy

type Raw = dict[str, Any]


class ConfigError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class RunConfig:
    timeline: Timeline
    accounts: list[AccountConfig]
    broker: SimBrokerConfig
    workers: int


def load(path: Path) -> RunConfig:
    try:
        raw: object = yaml.safe_load(path.read_text())
    except yaml.YAMLError as e:
        raise ConfigError(f"{path}: invalid YAML: {e}") from e
    root = _mapping(raw, "config")
    seed = root.get("seed", 0)
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ConfigError("seed: expected an integer")
    timeline = _timeline(_mapping(root.get("data"), "data"), path.parent, seed)
    symbols = sorted({s for snap in timeline for s in snap})
    accounts_raw = root.get("accounts")
    if not isinstance(accounts_raw, list) or not accounts_raw:
        raise ConfigError("accounts: must be a non-empty list")
    accounts = [
        _account(_mapping(a, f"accounts[{i}]"), symbols, f"accounts[{i}]")
        for i, a in enumerate(cast(list[object], accounts_raw))
    ]
    ids = [a.id for a in accounts]
    if len(set(ids)) != len(ids):
        raise ConfigError("accounts: ids must be unique")
    return RunConfig(
        timeline=timeline,
        accounts=accounts,
        broker=_build(SimBrokerConfig, _mapping(root.get("broker", {}), "broker"), "broker"),
        workers=_positive_int(root.get("workers", 4), "workers"),
    )


def _timeline(raw: Raw, base: Path, seed: int) -> Timeline:
    if "synthetic" in raw:
        spec = _mapping(raw["synthetic"], "data.synthetic")
        symbols = spec.get("symbols")
        if not isinstance(symbols, list) or not symbols:
            raise ConfigError("data.synthetic.symbols: must be a non-empty list")
        steps = _positive_int(spec.get("steps", 250), "data.synthetic.steps")
        return data.synthetic([str(s) for s in cast(list[object], symbols)], steps, seed=seed)
    if "csv" in raw:
        csv_path = base / str(raw["csv"])
        if not csv_path.exists():
            raise ConfigError(f"data.csv: file not found: {csv_path}")
        return data.load_csv(csv_path)
    raise ConfigError("data: needs either 'synthetic' or 'csv'")


def _account(raw: Raw, symbols: list[Symbol], where: str) -> AccountConfig:
    rule_raw = dict(_mapping(raw.get("rule"), f"{where}.rule"))
    kind = rule_raw.pop("type", None)
    rule: Rule
    match kind:
        case "sma_cross":
            rule = _build(SmaCross, rule_raw, f"{where}.rule")
        case "breakout":
            rule = _build(Breakout, rule_raw, f"{where}.rule")
        case _:
            raise ConfigError(f"{where}.rule.type: expected 'sma_cross' or 'breakout'")
    exits = _build(Exits, _mapping(raw.get("exits", {}), f"{where}.exits"), f"{where}.exits")
    try:
        strategy = RuleStrategy(
            rule, symbols, exits=exits, allocation=float(raw.get("allocation", 0.2))
        )
    except ValueError as e:
        raise ConfigError(f"{where}: {e}") from e
    return AccountConfig(
        id=str(raw.get("id") or where),
        strategy=strategy,
        cash=float(raw.get("cash", 100_000)),
        max_positions=_positive_int(raw.get("max_positions", 5), f"{where}.max_positions"),
    )


def _build[T](cls: type[T], raw: Raw, where: str) -> T:
    try:
        return cls(**raw)
    except (TypeError, ValueError) as e:
        raise ConfigError(f"{where}: {e}") from e


def _mapping(value: object, where: str) -> Raw:
    if not isinstance(value, dict):
        raise ConfigError(f"{where}: expected a mapping")
    return cast(Raw, value)


def _positive_int(value: object, where: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ConfigError(f"{where}: expected a positive integer")
    return value
