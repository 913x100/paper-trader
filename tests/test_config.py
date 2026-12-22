from pathlib import Path

import pytest

from paper_trader.config import ConfigError, load

EXAMPLE = Path(__file__).parent.parent / "examples" / "demo.yaml"

MINIMAL = """
data:
  synthetic: {symbols: [AAA], steps: 30}
accounts:
  - id: a1
    rule: {type: breakout, entry_lookback: 5, exit_lookback: 3}
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "run.yaml"
    path.write_text(text)
    return path


def test_example_config_loads() -> None:
    cfg = load(EXAMPLE)
    assert [a.id for a in cfg.accounts] == ["trend", "breakout", "fast-trend"]
    assert len(cfg.timeline) == 500


def test_minimal_config_uses_defaults(tmp_path: Path) -> None:
    cfg = load(write(tmp_path, MINIMAL))
    [account] = cfg.accounts
    assert account.cash == 100_000
    assert cfg.workers == 4
    assert cfg.broker.lot_size == 100


def test_csv_path_is_relative_to_the_config(tmp_path: Path) -> None:
    (tmp_path / "bars.csv").write_text(
        "ts,symbol,open,high,low,close,volume\n2027-01-04,AAA,10,11,9,10.5,100\n"
    )
    cfg = load(
        write(tmp_path, MINIMAL.replace("synthetic: {symbols: [AAA], steps: 30}", "csv: bars.csv"))
    )
    assert len(cfg.timeline) == 1


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("accounts: []", "data: expected a mapping"),
        (MINIMAL.replace("type: breakout", "type: magic"), r"accounts\[0\]\.rule\.type"),
        (MINIMAL.replace("entry_lookback: 5", "entry_lookback: 0"), "lookbacks must be positive"),
        (MINIMAL.replace("exit_lookback: 3", "exit_lookback: 3, colour: red"), "colour"),
        (MINIMAL + "workers: 0\n", "workers: expected a positive integer"),
        (
            MINIMAL.replace("synthetic: {symbols: [AAA], steps: 30}", "csv: missing.csv"),
            "not found",
        ),
        ("data: [", "invalid YAML"),
    ],
)
def test_bad_configs_name_the_problem(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load(write(tmp_path, text))


def test_duplicate_account_ids_are_rejected(tmp_path: Path) -> None:
    text = MINIMAL + "  - id: a1\n    rule: {type: sma_cross}\n"
    with pytest.raises(ConfigError, match="unique"):
        load(write(tmp_path, text))
