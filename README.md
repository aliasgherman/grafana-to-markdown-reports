# Project_GrafanaDB_To_Markdown_Reports

> **Read a Grafana dashboard JSON file, run its SQL queries against a database,
> profile the resulting timeseries for anomalies, and emit a Markdown report
> that LLMs (and humans) can read.**
> MySQL-first. PostgreSQL works for portable SQL. **Other datasource types
> (Prometheus, Elasticsearch, Loki, InfluxDB, …) are not supported — see
> [Limitations](#limitations) before using this on a real dashboard.**

The package ships three ways to use it:

| Mode | Command / entry point | Best for |
|---|---|---|
| Python library | `from grafana_to_markdown import generate_report` | Embedding in agents, MCP servers (e.g. Voice Agent MCP 2026 / Tite bot), cron jobs, other Python projects |
| CLI | `grafana-to-md --dashboard …` | One-off reports, shell pipelines |

---

## Table of contents

- [Quickstart](#quickstart)
- [Installation](#installation)
- [Configuration — no credentials in the code](#configuration--no-credentials-in-the-code)
- [Usage](#usage)
  - [Python API](#python-api)
  - [CLI](#cli)
  - [Python API reference (for consuming projects)](#python-api-reference--for-consuming-projects)
  - [Runnable example](#runnable-example)
- [Output format](#output-format)
- [How profiling works](#how-profiling-works)
- [Error handling](#error-handling)
- [Limitations](#limitations)
- [Using this as a library in another project](#using-this-as-a-library-in-another-project)
- [Security & publishing checklist](#security--publishing-checklist)
- [Project layout](#project-layout)
- [Development](#development)

---

## Quickstart

No database? Run the offline demo (a fake executor returns synthetic data):

```bash
uv sync --all-extras
uv run python examples/example_usage.py        # prints a sample Markdown report
uv run pytest -q                                # 20 tests, no DB needed
```

With a MySQL database, configure credentials and generate a real report:

```bash
cp .env.example .env          # fill in GRAFANA_MD_DB_* (see Configuration)
uv run grafana-to-md --dashboard grafana_json/network_level_kpis_for_bots.json \
    --from "2025-12-01 00:00:00" --to "2025-12-12 00:00:00" \
    --output reports/latest.md
```

```python
from grafana_to_markdown import generate_report

result = generate_report(
    time_from="2025-12-01 00:00:00",
    time_to="2025-12-12 00:00:00",
    report_template="grafana_json/network_level_kpis_for_bots.json",
    known_variable_values={"SITECODEFC": "FC6170", "AGGLEVEL": "CELL"},
    custom_report_title="Network level KPIs for Vodafone Qatar.",
)
print(result.markdown)   # Markdown document
print(result.errors)     # per-panel QueryErrors (empty on a clean run)
```

---

## Installation

Python ≥ 3.10. Dependencies: `pandas`, `numpy`, `scikit-learn`, `sqlalchemy`,
`pymysql`, `tabulate`, `loguru`.

### As a development / checkout install

```bash
uv sync --all-extras            # venv + pytest (dev install)
# or, without uv:
pip install -e ".[dev]"
```

### From another project (git install — not yet on PyPI)

```bash
# uv
uv add "grafana-to-markdown-reports @ git+https://github.com/aliasgherman/Project_GrafanaDB_To_Markdown_Reports@v1.0.0"

# pip / pipx (CLI only)
pip install "grafana-to-markdown-reports @ git+https://github.com/aliasgherman/Project_GrafanaDB_To_Markdown_Reports@v1.0.0"
pipx install "grafana-to-markdown-reports @ git+https://github.com/aliasgherman/Project_GrafanaDB_To_Markdown_Reports@v1.0.0"
```

### PostgreSQL support

Install the `postgres` extra, which pulls in `psycopg[binary]`:

```bash
uv add "grafana-to-markdown-reports[postgres] @ git+https://github.com/aliasgherman/Project_GrafanaDB_To_Markdown_Reports@v1.0.0"
```

> ⚠️ PostgreSQL is **best-effort**: it works only for dashboards whose SQL is
> portable. MySQL-isms (`CONVERT_TZ`, backtick-quoted identifiers, MySQL
> functions) will fail. See [Limitations](#limitations).

---

## Configuration — no credentials in the code

Copy `.env.example` to `.env` and fill it in (`.env` is gitignored; the CLI
loads `$CWD/.env`):

| Variable | Default | Purpose |
|---|---|---|
| `GRAFANA_MD_DB_USER` | — (required) | DB user |
| `GRAFANA_MD_DB_PASSWORD` | — (required) | DB password |
| `GRAFANA_MD_DB_HOST` | — (required) | DB host |
| `GRAFANA_MD_DB_PORT` | `3306` | DB port |
| `GRAFANA_MD_DB_TYPE` | `mysql+pymysql:` | SQLAlchemy dialect; `postgresql+psycopg:` for Postgres |

Alternatively, pass one of these explicitly to `generate_report()`:

- a `DatabaseConfig(user=..., password=..., host=..., port=..., db_type=...)`
- a ready SQLAlchemy `Engine`
- an `executor` callable `(query, database) -> pandas.DataFrame` — the escape
  hatch for tests, custom transports, or any query runner that returns a
  DataFrame (see [Using this as a library](#using-this-as-a-library-in-another-project)).

> **Security note:** pre-1.0 scripts in this repo's git history hardcoded a
> username/password/host. That history is still published — **rotate those
> credentials**. The current package contains none.

---

## Usage

### Python API

```python
from grafana_to_markdown import ExportFormat, generate_report, get_markdown_report

result = generate_report(
    "2025-12-01 00:00:00", "2025-12-12 00:00:00",
    "grafana_json/network_level_kpis_for_bots.json",
    known_variable_values={"SITECODEFC": "FC6170"},
    column_rename={"AGGREGATION_KEY_SITE": "ID"},   # rename columns before profiling
    export_format=ExportFormat.CSV,                 # per-panel fenced ```csv blocks
    output_path="reports/latest.md",                 # optional; no file written by default
)
print(result.markdown)
for panel in result.panels:
    print(panel.title, panel.status)                # ok / empty / text / error
```

Signature (all but the first three are keyword-only):

```python
generate_report(time_from, time_to, report_template, *,
    known_variable_values=None, column_rename=None, custom_report_title=None,
    export_format=ExportFormat.MARKDOWN, database=None,
    config=None, engine=None, executor=None,
    skip_profiling=DEFAULT_SKIP_PROFILING,
    output_path=None) -> ReportResult
```

> **Dashboard variables are supplied upfront, never prompted for.** If a
dashboard declares variables (in `templating.list` or `spec.variables`),
pass a dict with a value for *every* one of them as `known_variable_values`
when calling the function. There is no interactive prompting: a missing
value raises `MissingVariableError` before any query runs. The CLI likewise
takes all values from a `--variables` JSON file only.

`ReportResult` has `.markdown` (the document), `.panels` (a `PanelReport`
per panel), and `.errors` (the subset of panels whose query failed).
`database` is the default DB for unqualified queries only; when omitted it
is inferred from the first schema-qualified `FROM db.`table`` reference,
falling back to `"mysql"`.

The legacy `get_markdown_report(...)` still works and returns just the
Markdown string — but unlike the original it **raises** on fatal errors
instead of returning an error string.

Lower-level pieces are importable on their own: `get_all_panel_info()`,
`get_dashboard_variables()`, `replace_grafana_time_filter()`,
`replace_timezone_conversions()`, `profile_timeseries_dataframe()`,
`detect_anomalies_voting()`, `detect_latest_seasonal_anomaly()`,
`DatabaseConfig`, and the exception hierarchy in `grafana_to_markdown.errors`.

### CLI

```
usage: grafana-to-md --dashboard DASHBOARD [--from FROM] [--to TO]
                     [--output OUTPUT] [--format {MARKDOWN,CSV}]
                     [--database DATABASE] [--variables VARIABLES]
                     [--db-user DB_USER] [--db-password DB_PASSWORD]
                     [--db-host DB_HOST] [--db-port DB_PORT] [--db-type DB_TYPE]
```

```bash
# defaults: last 14 days, stdout, MARKDOWN format
uv run grafana-to-md --dashboard grafana_json/network_level_kpis_for_bots.json

# explicit range, write to file
uv run grafana-to-md --dashboard dash.json \
    --from "2025-12-01 00:00:00" --to "2025-12-12 00:00:00" \
    --output reports/latest.md

# variables from a JSON file {"SITE": "FC6170"} — every declared
# variable must be present; there is no interactive prompting
uv run grafana-to-md --dashboard dash.json --variables vars.json

# CSV blocks instead of Markdown tables
uv run grafana-to-md --dashboard dash.json --format CSV
```

`--db-*` flags override the environment for a single invocation. Exit code is
`1` (with the typed error on stderr) for fatal errors; per-panel failures
print the report anyway and are summarised in the `Report written to …`
line.


### Runnable example

`examples/example_usage.py` shows the library API in both modes:

```bash
uv run python examples/example_usage.py                 # offline demo
uv run python examples/example_usage.py --live --output reports/live.md
```

---

## Output format

A header (generation time, window, optional custom title) followed by one
section per panel:

```markdown
# Report
* Generated at : 2025-12-12 10:00:00
* Statistics between : 2025-12-01 00:00:00 till 2025-12-12 00:00:00
-- Network level KPIs --

---
## KPI title
- *DESCRIPTION* : panel description

| feature_name | min | max | average | percentile_10 | … |
| --- | --- | --- | --- | --- | --- |
| site=FC6170 :: KPI | … |
---

## Notes            ← text panel, shown raw
panel content
---

## Broken           ← per-panel query failure, report continues
<<ERROR in panel query>> SELECT … : Query execution failed: …
---
```

With `export_format=ExportFormat.CSV` each panel's frame is rendered as a
fenced ```` ```csv ```` block instead of a Markdown table. The profiled frame
has one row per **group × numeric column** (see below); `text`-type panels
are emitted unprofiled.

---

## How profiling works

Each panel query's DataFrame is summarised by
`profile_timeseries_dataframe()`:

- **Grouping:** non-numeric, non-datetime columns (e.g. `SITE`, `CELL`) are
  grouping keys, so a spike at one site is profiled against that site's own
  history, not a network-wide average. Row key: `site=FC6170 :: KPI`.
- **Stats:** min / max / mean, percentiles 10/50/90, latest value + timestamp.
- **Anomaly voting:** IsolationForest + LocalOutlierFactor (+ EllipticEnvelope
  when variance allows) vote per point. Bands are mutually exclusive and
  reachable with 3 detectors: `critical >= 2/3` of detectors,
  `medium >= 1/3`, `low > 0`.
- **Seasonal check:** the latest value is additionally scored against the
  same weekday+hour history with a robust median/MAD z-score, so a value
  normal overall but abnormal for its slot is flagged.
- Panels of type `text` / `marcusolsson-dynamictext-panel` etc. are shown
  raw/unprofiled (`DEFAULT_SKIP_PROFILING`); text panels are kept as context.

---

## Error handling

No error *strings* returned as if they were reports:

| Failure | Behaviour |
|---|---|
| Dashboard file missing / invalid JSON / no panels | raises `DashboardParseError` (fatal) |
| Required `$VAR` without a value | raises `MissingVariableError` (fatal; supply every declared variable upfront via `known_variable_values`) |
| DB credentials missing | raises `ConfigurationError` (fatal) |
| One panel's query fails | **not fatal** — recorded in `ReportResult.errors`, rendered as `<<ERROR in panel query>>`, remaining panels still render |

All derive from `GrafanaMdError`. Per-panel outcomes are available as
`result.panels[i].status` (`ok` / `empty` / `text` / `error`).

---

## Limitations

**Read this before pointing it at a real dashboard.** The tool was built for
MySQL dashboards with raw SQL; several Grafana features are silently or
loudly unsupported.

### Datasources — the big one

| | Status |
|---|---|
| **MySQL** (`mysql+pymysql:`) | ✅ First-class. This is what the bundled samples use. |
| **PostgreSQL** (`postgresql+psycopg:`, `[postgres]` extra) | ⚠️ Best-effort, portable SQL only |
| **Prometheus / PromQL, Elasticsearch, Loki, InfluxDB, ClickHouse, MS SQL Server, Oracle, MongoDB, Graphite, Tempo, …** | ❌ **Not supported** |
| **Multiple datasources in one dashboard** | ❌ Not supported |

Why: the parser extracts only `targets[].rawSql` (legacy) or
`data.spec.queries[].spec.query.spec.rawSql` (Grafana v2). It **ignores the
panel's `datasource` entirely** — type and UID are recorded on
`PanelDetails.p_datasource` but never used. Every panel's SQL is sent to
one configured SQLAlchemy engine / executor. A panel backed by Prometheus
has no `rawSql` (it has a PromQL `expr`), so it produces no query and the
panel renders as `empty`; a panel on a second MySQL instance is silently run
against the wrong database. There are no drivers for the other backends, and
non-SQL query languages (PromQL, LogQL, Lucene, Flux) cannot be executed by
a SQLAlchemy engine at all.

Other datasource-adjacent gaps:

- **Dashboard expressions (`__expr__`)** — skipped; the underlying queries
  are not merged or evaluated.
- **Annotations** — not rendered.
- **Non-raw-SQL targets** (metric/field selectors, query builders) — treated
  as empty panels.
- **Multiple targets per panel** — only the first target that runs is used;
  if it returns zero rows the panel is marked `empty` and later targets are
  not tried. Targets are never merged.
- **Time-range macros:** only `$__timeFilter(field)` is rewritten
  (`field BETWEEN '…' AND '…'`). **`$__from` and `$__to` are not handled**
  (nor are bare `$from` / `$to`), and neither are `$__interval`,
  `$__timeFrom`/`$__timeTo`, or `$__range*`: they are left as-is in the SQL
  and will fail in the database. Use `$__timeFilter(field)` in queries
  instead of `$__from`/`$__to` comparisons.
- **Variables:** only `$VAR`, `${VAR}`, and `${VAR:raw}` substitution.
  Query-style variables, defaults, multi-value/interval variables, and
  `$__all` are not evaluated. Every variable declared in the dashboard
  must be supplied upfront as a dict via `known_variable_values` (CLI:
  `--variables` JSON file); there is no interactive prompting — an
  un-supplied variable is a fatal `MissingVariableError`.
- **MySQL-specific rewriting:** `CONVERT_TZ(x, '+03:00', …)` pairs are
  normalised to UTC+0. Other dialects' timezone handling is untouched.
- **Panel nesting:** one level of `rows` is flattened; deeper nesting and
  `spec.elements` layouts beyond the current v2 shape are not guaranteed.

### Profiler

- Needs ≥ 10 numeric points per group × column before anomaly detection
  does anything; short/empty frames are still summarised (stats only).
- The timestamp column is found by name (`timestamp`, `time`, `date`,
  `datetime`, `dt`, `day_time`, `day_t`, `processdate`, `datetime_key`) or
  falls back to row index.
- Contamination is fixed at 1% by default; the profiler is descriptive, not
  a detector you can tune per panel via `generate_report()` (tune by calling
  `profile_timeseries_dataframe()` directly).

### Platform / operational

- No caching or scheduling, and no Grafana API integration — you supply a
  local dashboard JSON file path (the library does not accept an inline
  dashboard object).
- SQLAlchemy engines are cached in a module-global registry (thread-safe
  creation); `generate_report()` itself is otherwise stateless.

---

## Python API reference — for consuming projects

This is the recommended way to use the package from another Python project
(e.g. **Voice Agent MCP 2026**, where the Tite bot's MCP server should call
this instead of carrying a local copy of the code). The package is a plain
Python library: install it, import the functions below, call them from your
MCP tool / agent code. There is no server, HTTP endpoint, or daemon to run —
your consuming project owns the process, the credentials, and the dashboard
files.

### 1. Install it in the consuming project

```bash
# from Voice_Agent_MCP_2026 (uv)
uv add "grafana-to-markdown-reports @ git+https://github.com/aliasgherman/Project_GrafanaDB_To_Markdown_Reports@v1.0.0"
# or: pip install "grafana-to-markdown-reports @ git+https://github.com/aliasgherman/Project_GrafanaDB_To_Markdown_Reports@v1.0.0"
# pin a commit for reproducibility:
uv add "grafana-to-markdown-reports @ git+https://github.com/aliasgherman/Project_GrafanaDB_To_Markdown_Reports@<commit-sha>"
```

After this, `import grafana_to_markdown` works from any module in the
consuming project. Nothing is copied into the repo; the single source of
truth is this repository's tagged releases.

### 2. What you must provide from the consuming project

| Need | How |
|---|---|
| **Dashboard JSON files** | `generate_report()` takes a **file path only** (no inline dict). Ship the dashboards inside the consuming repo (e.g. `Voice_Agent_MCP_2026/dashboards/…json`), fetch them from Grafana, or write them to a temp file — then pass the path. |
| **Credentials** | Set `GRAFANA_MD_DB_*` in the *consuming process's* environment. The library reads `os.environ` only — it does **not** load `.env` files (only the CLI does). Load `.env` in your app startup (e.g. `python-dotenv`) or pass `config=`/`engine=`/`executor=` explicitly. |
| **Variable values** | Every `$VAR` declared in the dashboard must be supplied upfront as a dict via `known_variable_values`. There is no interactive prompting — a missing value raises `MissingVariableError` before any query runs. |

### 3. The main entry point: `generate_report()`

```python
from grafana_to_markdown import ExportFormat, generate_report

result = generate_report(
    time_from="2025-12-01 00:00:00",          # "YYYY-MM-DD HH:MM:SS"
    time_to="2025-12-12 00:00:00",
    report_template="dashboards/network_level_kpis_for_bots.json",
    known_variable_values={"SITECODEFC": "FC6170", "AGGLEVEL": "CELL"},
    custom_report_title="Network level KPIs for Vodafone Qatar.",
    output_path=None,                          # set to a .md path to also write a file
)
```

| Parameter | Default | Meaning |
|---|---|---|
| `time_from`, `time_to` | required | Window; fractional seconds are truncated. Only used via `$__timeFilter(field)` in the SQL — `$__from` / `$__to` are **not** handled (see [Limitations](#limitations)). |
| `report_template` | required | Path (`str` or `Path`) to a legacy or Grafana v2 dashboard JSON file. |
| `known_variable_values` | `None` | Dict of `{variable_name: value}` for **every** variable declared in the dashboard, supplied upfront at call time. There is no prompting: a missing entry raises `MissingVariableError` before any query runs. |
| `column_rename` | `None` | `{old_column: new_name}` applied to each query's DataFrame before profiling. |
| `custom_report_title` | `None` | Extra `-- title --` line under the report header. |
| `export_format` | `ExportFormat.MARKDOWN` | `MARKDOWN` (Markdown tables) or `CSV` (fenced ```` ```csv ```` blocks per panel). Accepts the strings `"MARKDOWN"`/`"CSV"` too. |
| `database` | `None` | Default DB for unqualified queries; if omitted, inferred from the first `FROM db.`table`` reference, else `"mysql"`. |
| `config` | `None` | `DatabaseConfig` — overrides env credentials. |
| `engine` | `None` | A ready SQLAlchemy `Engine` — overrides `config`/env. Reuse one across calls. |
| `executor` | `None` | Callable `(query: str, database: str \| None) -> pandas.DataFrame` — your own query runner. Takes precedence over `engine`/`config`. Ideal for tests or non-SQLAlchemy transports. |
| `skip_profiling` | `DEFAULT_SKIP_PROFILING` | Panel `type` values rendered raw instead of profiled: `{"text", "annolist", "news", "marcusolsson-dynamictext-panel"}`. |
| `output_path` | `None` | If set, also write the Markdown to this `.md` path (parents are created). |

**Returns `ReportResult`:** `.markdown: str` (the full document), `.panels: list[PanelReport]`, `.errors: list[QueryError]` (per-panel failures; fatal errors raise instead — see [Error handling](#error-handling)).

**Threading / reuse:** the function is stateless apart from the module-global
SQLAlchemy engine cache (creation is lock-guarded). Create one `Engine`
outside your tool handler and pass it in for repeated calls; do not share a
single `executor` that holds non-thread-safe state without your own lock.

### 4. Other public functions

All are importable from the top level (`from grafana_to_markdown import …`)
unless marked otherwise.

**Report layer (`report.py`)**

```python
get_markdown_report(time_from, time_to, report_template, known_variable_values=None,
                    column_rename=None, custom_report_title=None, **kwargs) -> str
```
Legacy convenience wrapper: same as `generate_report(...)` but returns only
the Markdown string (fatal errors still raise, per-panel errors are embedded
as `<<ERROR in panel query>>`).

```python
save_markdown(content: str, file_path: str | Path) -> Path
```
Write `content` to `file_path` (must end in `.md`; parent dirs are created);
returns the path.

```python
class ExportFormat(str, Enum): MARKDOWN = "MARKDOWN"; CSV = "CSV"
DEFAULT_SKIP_PROFILING: frozenset[str]   # see generate_report() above
```

**Dashboard parsing (`parser.py`)**

```python
get_all_panel_info(json_file_path, replace_timezones=True) -> tuple[list[PanelDetails], list[str]]
```
Parse a dashboard file (legacy `panels` list, one level of nested `rows`, or
Grafana v2 `spec.elements`). Returns `(panels, variable_names)`. Raises
`DashboardParseError` on missing/invalid/empty dashboards.

```python
get_dashboard_variables(db_json: dict) -> list[str]     # variable names only, from an already-loaded dict
load_json_file_as_dict(filepath) -> dict                   # raises DashboardParseError on any failure
replace_timezone_conversions(sql: str | None) -> str | None
#   normalises CONVERT_TZ(x, '+HH:MM', '+HH:MM') offset pairs to '+00:00', '+00:00'
```

`PanelDetails` is a dataclass: `p_type, p_title, p_datasource, p_targets,
p_queries` (list of raw SQL strings, `None` for non-raw-SQL targets),
`p_content, p_desc`.

**Query rewriting (`query.py`)**

```python
replace_grafana_time_filter(query: str, time_from: str, time_to: str) -> str
# "$__timeFilter(field)" -> "field BETWEEN '<time_from>' AND '<time_to>'"
# also rewrites convert_tz(..., '+03:00', ...) -> convert_tz(..., '+00:00', ...)
```

**Profiling (`profiler.py`)** — usable standalone, no dashboard needed:

```python
profile_timeseries_dataframe(df, contamination=0.01, medium_anomalies_to_keep=3,
                             critical_anomalies_to_keep=5,
                             datetime_fields=DATE_TIME_POSSIBLE_FIELDS) -> pd.DataFrame
```
One summary row per *group × numeric column*: `feature_name` (`site=FC6170 :: KPI`),
`min/max/average`, `percentile_10/50/90`, `last_timestamp/last_value`,
`is_last_value_an_anomaly`, anomaly counts, `latest_{critical,medium,low}_anomaly`,
and recent `*_anomaly_i` details. Non-numeric, non-datetime columns are
grouping keys; the timestamp column is found by name from
`DATE_TIME_POSSIBLE_FIELDS` (`timestamp`, `time`, `date`, …) or falls back to
row index. Empty frame → empty DataFrame.

```python
detect_anomalies_voting(values, contamination=0.01, random_state=91, min_variance=1e-8)
    -> (anomaly_fraction, is_low, is_medium, is_critical)  # mutually exclusive bool masks; <10 points -> all False
detect_latest_seasonal_anomaly(values, timestamps, min_history=5, threshold=3.5) -> (bool, score | None)
auto_recognize_categorical_columns(df, datetime_col) -> list[str]
smart_round(x, significant_digits=4)
```

**Configuration (`config.py`)**

```python
@dataclass(frozen=True)
class DatabaseConfig:
    user: str; password: str; host: str; port: int = 3306
    db_type: str = "mysql+pymysql:"   # e.g. "postgresql+psycopg:"
    @classmethod
    def from_env(cls, prefix="GRAFANA_MD_DB_") -> DatabaseConfig  # raises ConfigurationError
```

**Database access (`db.py` — import from the submodule, not the top level)**

```python
from grafana_to_markdown.db import Executor, build_connection_string, get_engine, read_table

read_table(query, database=None, *, config=None, engine=None, executor=None) -> pd.DataFrame
#   exactly one backend: executor > engine > config (defaults to DatabaseConfig.from_env()).
#   Any execution failure raises QueryError.
get_engine(config, database) -> sqlalchemy.engine.Engine   # cached, pool_pre_ping, pool_recycle=280
build_connection_string(config, database) -> str           # pure helper
Executor = Callable[[str, str | None], pd.DataFrame]
```

**Errors & result types (`errors.py`)**

```python
GrafanaMdError(Exception)            # base class — catch this for any fatal failure
├── DashboardParseError              # bad/missing dashboard file
├── MissingVariableError(variable)   # .variable attribute
├── ConfigurationError                # missing DB credentials
└── QueryError(message, panel_title=None, query=None)  # per-panel; .panel_title, .query (truncated)

class PanelStatus(str, Enum): OK="ok" | EMPTY="empty" | TEXT="text" | ERROR="error"
@dataclass PanelReport: title, status, markdown="", error: QueryError | None = None
@dataclass ReportResult: markdown, panels=[] ; .errors -> [p.error for p in panels if p.error]
```

### 5. Example: exposing it as an MCP tool (Tite bot)

```python
# Voice_Agent_MCP_2026/.../tools/grafana_reports.py
from datetime import datetime, timedelta
from pathlib import Path

from grafana_to_markdown import GrafanaMdError, generate_report

DASHBOARDS = Path(__file__).parent.parent / "dashboards"   # shipped with the consuming repo

def get_kpi_report(site: str, days: int = 7) -> str:
    """Return a Markdown KPI report for a site over the last `days` days."""
    end = datetime.now()
    try:
        result = generate_report(
            time_from=(end - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S"),
            time_to=end.strftime("%Y-%m-%d %H:%M:%S"),
            report_template=DASHBOARDS / "network_level_kpis_for_bots.json",
            known_variable_values={"SITECODEFC": site},
        )
    except GrafanaMdError as e:                       # fatal: bad dashboard / missing var / no credentials
        return f"Could not generate report: {type(e).__name__}: {e}"
    if result.errors:                                # per-panel failures are NOT fatal
        result.markdown += "\n\n*Note: some panels failed — see the <<ERROR in panel query>> sections.*\n"
    return result.markdown

# Register with your MCP server, e.g.:
# @mcp.tool()
# def grafana_kpi_report(site: str, days: int = 7) -> str:
#     return get_kpi_report(site, days)
```

Notes for the MCP integration:

- **Credentials come from the MCP server's environment** (`GRAFANA_MD_DB_*`),
  never from the LLM/user — keep them out of tool inputs.
- **Per-panel failures should be surfaced, not hidden:** return the Markdown
  plus `result.errors`/`panels[i].status` so the agent can tell the user a
  panel failed instead of presenting partial data as complete.
- **Missing variables are fatal by design** — validate `known_variable_values`
  against `get_dashboard_variables()` / `get_all_panel_info()` before calling
  if you want a friendlier error than `MissingVariableError`.
- For tests, pass a fake `executor` returning a synthetic DataFrame — no DB
  needed (see `tests/test_parser_and_report.py` in this repo).

## Security & publishing checklist

Before making this repository public:

- [x] Credentials are environment-only (`.env` gitignored, `.env.example`
      committed with placeholders).
- [ ] **Rotate any credentials that ever appeared in git history** — the
      pre-1.0 flat scripts hardcoded one; see the note in [Configuration](#configuration--no-credentials-in-the-code).
- [ ] **Scrub the sample dashboards.** `grafana_json/*.json` are real
      dashboards: they contain the datasource UID (`vYRvbvDVk`) and internal
      schema/table names (e.g. `naamprivate.*`). Sanitise or replace them
      with synthetic fixtures before publishing.
- [ ] Check `git log --all -p | grep -iE 'password|secret|token'` for leaks.

License: MIT (see [LICENSE](LICENSE)).

---

## Project layout

```
├── grafana_json/                    # sample dashboard JSON files (MySQL)
├── examples/
│   └── example_usage.py             # offline demo + --live mode
├── src/grafana_to_markdown/
│   ├── __init__.py                  # public API
│   ├── __main__.py                  # grafana-to-md CLI
│   ├── report.py                    # generate_report / get_markdown_report
│   ├── parser.py                    # legacy + v2 dashboard JSON → panels
│   ├── query.py                     # $__timeFilter / CONVERT_TZ rewriting
│   ├── db.py                        # SQLAlchemy engines, read_table
│   ├── config.py                     # DatabaseConfig (env-driven)
│   ├── profiler.py                  # timeseries profiling + anomaly voting
│   └── errors.py                    # typed errors + ReportResult/PanelReport
├── tests/                           # pytest (no DB needed — fake executors)
└── pyproject.toml
```

## Development

```bash
uv sync --all-extras
uv run pytest -q          # 20 tests
uv run python examples/example_usage.py   # offline demo
```

Contributions welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).
