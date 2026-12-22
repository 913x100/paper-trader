from pathlib import Path

import pytest

from paper_trader.cli import main

EXAMPLE = Path(__file__).parent.parent / "examples" / "demo.yaml"


def test_run_prints_a_row_per_account(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", str(EXAMPLE)]) == 0
    out = capsys.readouterr().out
    for account in ("trend", "breakout", "fast-trend"):
        assert account in out


def test_plot_writes_a_png(tmp_path: Path) -> None:
    png = tmp_path / "equity.png"
    assert main(["run", str(EXAMPLE), "--plot", str(png)]) == 0
    assert png.read_bytes().startswith(b"\x89PNG")


def test_bad_config_exits_with_status_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("accounts: []\n")
    assert main(["run", str(bad)]) == 2
    assert "data: expected a mapping" in capsys.readouterr().out


def test_missing_config_file_exits_with_status_2(tmp_path: Path) -> None:
    assert main(["run", str(tmp_path / "nope.yaml")]) == 2
