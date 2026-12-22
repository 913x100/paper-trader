import itertools
import math
from pathlib import Path

import pytest

from paper_trader.data import load_csv, synthetic

HEADER = "ts,symbol,open,high,low,close,volume\n"


def test_synthetic_is_reproducible_per_seed() -> None:
    assert synthetic(["AAA", "BBB"], 30, seed=7) == synthetic(["AAA", "BBB"], 30, seed=7)
    assert synthetic(["AAA"], 30, seed=7) != synthetic(["AAA"], 30, seed=8)


def test_synthetic_skips_weekends() -> None:
    timeline = synthetic(["AAA"], 10)
    assert len(timeline) == 10
    assert all(snap["AAA"].ts.weekday() < 5 for snap in timeline)


def test_synthetic_bars_chain_close_to_open() -> None:
    timeline = synthetic(["AAA"], 5, seed=1)
    for prev, cur in itertools.pairwise(timeline):
        assert math.isclose(cur["AAA"].open, prev["AAA"].close, abs_tol=0.01)


def test_load_csv_groups_rows_by_timestamp_in_time_order(tmp_path: Path) -> None:
    path = tmp_path / "bars.csv"
    path.write_text(
        HEADER
        + "2027-01-05,AAA,11,12,10,11.5,100\n"
        + "2027-01-04,AAA,10,11,9,10.5,100\n"
        + "2027-01-04,BBB,20,21,19,20.5,100\n"
    )
    timeline = load_csv(path)
    assert [sorted(snap) for snap in timeline] == [["AAA", "BBB"], ["AAA"]]
    assert timeline[0]["AAA"].close == 10.5


def test_load_csv_with_only_a_header_is_empty(tmp_path: Path) -> None:
    path = tmp_path / "bars.csv"
    path.write_text(HEADER)
    assert load_csv(path) == []


def test_load_csv_reports_the_bad_line(tmp_path: Path) -> None:
    path = tmp_path / "bars.csv"
    path.write_text(HEADER + "2027-01-04,AAA,10,11,9,10.5,100\n2027-01-05,AAA,10,9,11,10,100\n")
    with pytest.raises(ValueError, match=r"bars\.csv:3"):
        load_csv(path)
