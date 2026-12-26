"""CLI: ``python -m grafana_to_markdown`` / ``grafana-to-md``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

from .config import DatabaseConfig
from .errors import GrafanaMdError
from .report import ExportFormat, generate_report


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader into os.environ (existing env wins)."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="grafana-to-md",
        description="Generate a Markdown report from a Grafana dashboard JSON file.",
    )
    parser.add_argument("--dashboard", required=True, help="Path to a Grafana dashboard JSON file")
    parser.add_argument("--from", dest="time_from", default=None,
                        help="Start, 'YYYY-MM-DD HH:MM:SS' (default: 14 days ago)")
    parser.add_argument("--to", dest="time_to", default=None,
                        help="End, 'YYYY-MM-DD HH:MM:SS' (default: now)")
    parser.add_argument("--output", "-o", default=None, help="Write Markdown here (.md) instead of stdout")
    parser.add_argument("--format", choices=["MARKDOWN", "CSV"], default="MARKDOWN")
    parser.add_argument("--database", default=None,
                        help="Default database for unqualified queries (default: inferred from the query, else 'mysql')")
    parser.add_argument("--variables", default=None,
                        help="JSON file mapping every dashboard variable name to its value, e.g. {\"SITE\": \"FC6170\"} (all values must be present; there is no interactive prompting)")
    parser.add_argument("--db-user", default=None)
    parser.add_argument("--db-password", default=None)
    parser.add_argument("--db-host", default=None)
    parser.add_argument("--db-port", default=None)
    parser.add_argument("--db-type", default=None)
    args = parser.parse_args(argv)
    _load_dotenv(Path.cwd() / ".env")
    _load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    end = datetime.strptime(args.time_to, "%Y-%m-%d %H:%M:%S") if args.time_to else datetime.now()
    start = datetime.strptime(args.time_from, "%Y-%m-%d %H:%M:%S") if args.time_from else end - timedelta(days=14)

    known: dict | None = None
    if args.variables:
        known = json.loads(Path(args.variables).read_text(encoding="utf-8"))

    # DB credentials: explicit --db-* flags override the environment.
    import os
    for flag, env_key in (("db_user", "GRAFANA_MD_DB_USER"), ("db_password", "GRAFANA_MD_DB_PASSWORD"),
                          ("db_host", "GRAFANA_MD_DB_HOST"), ("db_port", "GRAFANA_MD_DB_PORT"),
                          ("db_type", "GRAFANA_MD_DB_TYPE")):
        value = getattr(args, flag, None)
        if value:
            os.environ[env_key] = str(value)

    try:
        result = generate_report(
            start.strftime("%Y-%m-%d %H:%M:%S"),
            end.strftime("%Y-%m-%d %H:%M:%S"),
            args.dashboard,
            known_variable_values=known,
            export_format=ExportFormat(args.format),
            database=args.database,
            output_path=args.output,
        )
    except GrafanaMdError as e:
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if args.output:
        print(f"Report written to {args.output} ({len(result.errors)} panel error(s))")
    else:
        print(result.markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
