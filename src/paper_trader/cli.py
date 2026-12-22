"""`paper-trader run CONFIG`: run a config, print a per-account table, optionally plot."""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path

from rich import box
from rich.console import Console
from rich.table import Table

from paper_trader import config, engine, plot, report
from paper_trader.signals import ExitReason


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="paper-trader", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run", help="run a YAML config")
    run_p.add_argument("config", type=Path)
    run_p.add_argument("--plot", type=Path, metavar="PNG", help="write the equity curves here")
    args = parser.parse_args(argv)

    console = Console()
    try:
        cfg = config.load(args.config)
    except (config.ConfigError, OSError) as e:
        console.print(f"[red]error:[/red] {e}")
        return 2

    result = asyncio.run(engine.run(cfg.timeline, cfg.accounts, cfg.broker, cfg.workers))
    reports = report.build(result, {a.id: a.cash for a in cfg.accounts})
    console.print(_table(reports, bars=len(cfg.timeline)))

    if args.plot:
        try:
            plot.equity_curves(result, args.plot)
        except ModuleNotFoundError:
            console.print(
                "[red]error:[/red] plotting needs matplotlib: pip install 'paper-trader[plot]'"
            )
            return 2
        console.print(f"equity curves written to {args.plot}")
    return 0


_EXIT_COLUMNS = {
    ExitReason.SIGNAL: "sig",
    ExitReason.STOP_LOSS: "stop",
    ExitReason.TRAILING_STOP: "trail",
    ExitReason.TIME_STOP: "time",
}


def _table(reports: Sequence[report.AccountReport], bars: int) -> Table:
    table = Table(
        title=f"paper-trader · {bars} bars",
        caption="exits by reason: sig / stop / trail / time",
        box=box.SIMPLE_HEAD,
        pad_edge=False,
        collapse_padding=True,
    )
    table.add_column("account", no_wrap=True)
    for col in ("return", "max DD", "trades", "win", *_EXIT_COLUMNS.values(), "rej", "open"):
        table.add_column(col, justify="right", no_wrap=True)
    for r in reports:
        ret_style = "green" if r.total_return >= 0 else "red"
        table.add_row(
            r.account_id,
            f"[{ret_style}]{r.total_return:+.2%}[/{ret_style}]",
            f"{r.max_drawdown:.2%}",
            str(r.closed_trades),
            "-" if r.win_rate is None else f"{r.win_rate:.0%}",
            *(str(r.exits[reason]) for reason in _EXIT_COLUMNS),
            str(r.rejections.total()),
            str(r.open_positions),
        )
    return table


if __name__ == "__main__":
    sys.exit(main())
