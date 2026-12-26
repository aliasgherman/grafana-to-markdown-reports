"""Runnable example of the grafana_to_markdown API.

Two modes:

    # 1) OFFLINE DEMO (default, no database needed):
    #    a fake executor returns synthetic timeseries, so you can see the
    #    Markdown structure, profiling and per-panel handling instantly.
    uv run python examples/example_usage.py

    # 2) LIVE (real database, credentials from .env):
    cp .env.example .env   # fill in GRAFANA_MD_DB_* values
    uv run python examples/example_usage.py --live --output reports/live.md

The demo uses grafana_json/network_level_kpis_for_bots.json, which
declares no variables.  Dashboards with $VARs need known_variable_values.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from grafana_to_markdown import ExportFormat, generate_report

DASHBOARD = Path(__file__).resolve().parent.parent / "grafana_json" / "network_level_kpis_for_bots.json"
TIME_FROM, TIME_TO = "2025-12-01 00:00:00", "2025-12-12 00:00:00"


def _fake_executor(query: str, database: str | None) -> pd.DataFrame:
    """Stand-in for a real DB: 14 days hourly, one bad spike in `kpi`."""
    ts = pd.date_range(TIME_FROM, periods=14 * 24, freq="h")
    kpi = 10.0 + np.sin(np.arange(len(ts)) / 12.0) + np.random.default_rng(91).normal(0, 0.3, len(ts))
    kpi[100] = 999.0  # one gross outlier -> profiler should flag it
    return pd.DataFrame({"timestamp": ts, "site": ["S1"] * len(ts), "kpi": kpi})


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (the package reads os.environ only)."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="grafana_to_markdown example")
    parser.add_argument("--live", action="store_true",
                        help="Query the real DB (needs .env) instead of synthetic data")
    parser.add_argument("--output", default=None, help="Write Markdown here instead of printing")
    parser.add_argument("--format", choices=["MARKDOWN", "CSV"], default="MARKDOWN")
    args = parser.parse_args(argv)

    if args.live:
        _load_dotenv(Path(__file__).resolve().parent.parent / ".env")
        kwargs: dict = {}
    else:
        kwargs = {"executor": _fake_executor}

    result = generate_report(
        TIME_FROM, TIME_TO, DASHBOARD,
        custom_report_title="Example report",
        export_format=ExportFormat(args.format),
        output_path=args.output,
        **kwargs,
    )

    print(f"Panels rendered: {len(result.panels)} | errors: {len(result.errors)}")
    for panel in result.panels:
        print(f"  [{panel.status.value}] {panel.title}")
        if panel.error:
            print(f"      -> {panel.error}")
    if not args.output:
        print("\n" + result.markdown[:3000] + "\n... (truncated)")
    else:
        print(f"\nWrote {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
