# pyright: basic
# matplotlib's type stubs leave many parameters Unknown, which strict mode rejects.
"""Equity-curve chart. matplotlib is an optional extra, imported only when plotting."""

from __future__ import annotations

from pathlib import Path

from paper_trader.engine import RunResult


def equity_curves(result: RunResult, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(9, 4.5))
    for account_id, curve in result.equity.items():
        xs = mdates.date2num([p.ts for p in curve])
        ax.plot(xs, [p.equity for p in curve], label=account_id)
    ax.xaxis_date()
    ax.set_ylabel("equity")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.autofmt_xdate()
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
