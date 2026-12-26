"""Report generation: dashboard JSON + DB -> Markdown/CSV report.

Fatal errors (unreadable dashboard, missing variable, bad config) raise
:class:`~grafana_to_markdown.errors.GrafanaMdError` subclasses.  A single
panel's query failure does not abort the report: it is recorded in
:class:`~grafana_to_markdown.errors.PanelReport` (``status=ERROR``) and
rendered as an ``<<ERROR in panel query>>`` section; inspect
``ReportResult.errors`` programmatically.  ``generate_report`` never writes
a file unless ``output_path`` is given (the legacy version silently wrote
``./markdown_report.md`` on every call).
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger

from .db import Executor, read_table
from .errors import (
    MissingVariableError,
    PanelReport,
    PanelStatus,
    QueryError,
    ReportResult,
)
from .parser import PanelDetails, get_all_panel_info
from .profiler import profile_timeseries_dataframe
from .query import replace_grafana_time_filter

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

    from .config import DatabaseConfig

#: Panel types whose raw table is shown unprofiled (textual / dynamic text).
DEFAULT_SKIP_PROFILING: frozenset[str] = frozenset(
    {"text", "annolist", "news", "marcusolsson-dynamictext-panel"}
)


class ExportFormat(str, Enum):
    MARKDOWN = "MARKDOWN"
    CSV = "CSV"


def save_markdown(content: str, file_path: str | Path) -> Path:
    """Write ``content`` to ``file_path`` (must end in ``.md``); return the path."""
    path = Path(file_path)
    if path.suffix.lower() != ".md":
        raise ValueError("File path must end with '.md'")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _substitute_variables(query: str, variable_values: dict[str, str]) -> str:
    for name, value in variable_values.items():
        query = query.replace(f"${{{name}:raw}}", str(value))
        # Quoted substitutions: escape embedded single quotes (SQL '' doubling)
        # so a value cannot break out of the literal. ${VAR:raw} is verbatim
        # by design — only pass trusted values for it.
        quoted = f"'{str(value).replace(chr(39), chr(39) * 2)}'"
        query = query.replace(f"${{{name}}}", quoted)
        query = query.replace(f"${name}", quoted)
    return query


def _render_panel(
    panel: PanelDetails,
    time_from: str,
    time_to: str,
    variable_values: dict[str, str],
    *,
    database: str | None,
    config: DatabaseConfig | None,
    engine: Engine | None,
    executor: Executor | None,
    column_rename: dict | None,
    export_format: ExportFormat,
    skip_profiling: frozenset[str],
) -> PanelReport:
    title = panel.p_title or "Untitled panel"
    if not panel.p_queries:
        if panel.p_content:
            return PanelReport(
                title=title,
                status=PanelStatus.TEXT,
                markdown=(
                    f"---\n## {title}\n- *DESCRIPTION* : {panel.p_desc}\n\n{panel.p_content}\n---\n"
                ),
            )
        return PanelReport(title=title, status=PanelStatus.EMPTY)

    for raw_query in panel.p_queries:
        if not raw_query:
            continue
        try:
            query = replace_grafana_time_filter(
                _substitute_variables(raw_query, variable_values), time_from, time_to
            )
            df = read_table(query, database, config=config, engine=engine, executor=executor)
            if df.empty:
                return PanelReport(title=title, status=PanelStatus.EMPTY)
            if column_rename:
                df = df.rename(columns=column_rename)
            frame = df if panel.p_type in skip_profiling else profile_timeseries_dataframe(df)
            body = (
                f"```csv\n{frame.to_csv(index=False)}\n```"
                if export_format is ExportFormat.CSV
                else frame.to_markdown(index=False)
            )
            return PanelReport(
                title=title,
                status=PanelStatus.OK,
                markdown=f"---\n## {title}\n- *DESCRIPTION* : {panel.p_desc}\n\n{body}\n---\n",
            )
        except QueryError as e:
            logger.error("Panel '{}' query failed: {}", title, e)
            return PanelReport(
                title=title,
                status=PanelStatus.ERROR,
                markdown=f"---\n## {title}\n<<ERROR in panel query>> {raw_query} : {e}\n---\n",
                error=QueryError(str(e), panel_title=title, query=raw_query),
            )
    return PanelReport(title=title, status=PanelStatus.EMPTY)


def generate_report(
    time_from: str,
    time_to: str,
    report_template: str | Path,
    *,
    known_variable_values: dict | None = None,
    column_rename: dict | None = None,
    custom_report_title: str | None = None,
    export_format: ExportFormat | str = ExportFormat.MARKDOWN,
    database: str | None = None,
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    executor: Executor | None = None,
    skip_profiling: frozenset[str] = DEFAULT_SKIP_PROFILING,
    output_path: str | Path | None = None,
) -> ReportResult:
    """Build a report for ``report_template`` over ``[time_from, time_to]``.

    ``database`` is only used when no ``executor``/``engine`` is given and the
    query is not schema-qualified.  All dashboard variables must be supplied
    upfront via ``known_variable_values`` (a dict of every variable name to
    its value); there is no interactive prompting — a missing variable
    raises :class:`~grafana_to_markdown.errors.MissingVariableError` before
    any query runs.  Raises on fatal errors; per-panel query failures land
    in ``ReportResult.errors``.
    """
    fmt = ExportFormat(export_format) if not isinstance(export_format, ExportFormat) else export_format
    time_from, time_to = time_from.split(".")[0], time_to.split(".")[0]
    panels, variables = get_all_panel_info(report_template)

    # All variables are required upfront: pass a dict with a value for every
    # variable declared in the dashboard. No prompting, ever.
    variable_values: dict[str, str] = {}
    for variable in variables:
        if known_variable_values and variable in known_variable_values:
            variable_values[variable] = str(known_variable_values[variable])
        else:
            raise MissingVariableError(variable)

    header = (
        "# Report\n"
        f"* Generated at : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"* Statistics between : {time_from} till {time_to}\n"
    )
    if custom_report_title:
        header += f"-- {custom_report_title} --\n"

    rendered: list[PanelReport] = []
    body_parts: list[str] = []
    for panel in panels:
        result = _render_panel(
            panel, time_from, time_to, variable_values,
            database=database, config=config, engine=engine, executor=executor,
            column_rename=column_rename, export_format=fmt, skip_profiling=skip_profiling,
        )
        rendered.append(result)
        body_parts.append(result.markdown)

    # CSV export renders each panel's frame as a fenced ```csv block
    # (there is no single CSV document spanning panels).
    markdown = header + "".join(body_parts)
    if output_path:
        save_markdown(markdown, output_path)
    return ReportResult(markdown=markdown, panels=rendered)


def get_markdown_report(
    time_from: str,
    time_to: str,
    report_template: str | Path,
    known_variable_values: dict | None = None,
    column_rename: dict | None = None,
    custom_report_title: str | None = None,
    **kwargs,
) -> str:
    """Backwards-compatible wrapper: return just the Markdown string.

    Unlike the original, fatal errors raise
    :class:`~grafana_to_markdown.errors.GrafanaMdError` instead of being
    returned as an error string; per-panel query errors are embedded in the
    Markdown as ``<<ERROR in panel query>>`` sections.
    """
    return generate_report(
        time_from, time_to, report_template,
        known_variable_values=known_variable_values,
        column_rename=column_rename,
        custom_report_title=custom_report_title,
        **kwargs,
    ).markdown
