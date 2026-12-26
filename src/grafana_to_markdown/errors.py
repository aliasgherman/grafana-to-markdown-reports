"""Typed error model for grafana_to_markdown.

The legacy code returned error *strings* (``"Exception when trying to get
KPI report..."``) and ``print()``-ed parse failures, which made callers
unable to distinguish a bad dashboard file from a missing variable from a
dead database.  Every failure now raises a subclass of
:class:`GrafanaMdError`:

* :class:`DashboardParseError` — dashboard JSON missing / invalid / no panels.
* :class:`MissingVariableError` — a required ``$VAR`` has no value.
* :class:`ConfigurationError` — DB credentials not configured.
* :class:`QueryError` — a panel query failed (per-panel; see below).

Fatal errors (parse / variable / configuration) propagate out of
:func:`grafana_to_markdown.report.generate_report`.  Per-panel query
failures are *not* fatal: they are captured in
:class:`PanelReport.error` / ``ReportResult.errors`` and rendered as
``<<ERROR in panel query>>`` sections, so one bad panel does not lose the
rest of the report.  The legacy :func:`get_markdown_report` wrapper still
returns a plain ``str`` but raises on fatal errors instead of returning
an error string.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class GrafanaMdError(Exception):
    """Base class for all grafana_to_markdown errors."""


class DashboardParseError(GrafanaMdError):
    """The dashboard JSON could not be read, decoded or interpreted."""


class MissingVariableError(GrafanaMdError):
    """A dashboard variable was not supplied via ``known_variable_values``."""

    def __init__(self, variable: str) -> None:
        self.variable = variable
        super().__init__(
            f"Variable '{variable}' is required but not present in "
            "known_variable_values. Pass a dict with a value for every "
            "variable declared in the dashboard; prompting is not supported."
        )


class ConfigurationError(GrafanaMdError):
    """Required configuration (e.g. DB credentials) is missing."""


class QueryError(GrafanaMdError):
    """A panel's SQL query failed to execute."""

    def __init__(self, message: str, *, panel_title: str | None = None, query: str | None = None) -> None:
        self.panel_title = panel_title
        self.query = (query or "")[:400]
        super().__init__(message)


class PanelStatus(str, Enum):
    OK = "ok"
    EMPTY = "empty"      # query ran, returned no rows
    TEXT = "text"        # text/content panel, no query
    ERROR = "error"      # query failed; see PanelReport.error


@dataclass
class PanelReport:
    """Outcome of rendering a single panel."""

    title: str
    status: PanelStatus
    markdown: str = ""
    error: QueryError | None = None


@dataclass
class ReportResult:
    """Result of :func:`generate_report`: the Markdown plus per-panel detail."""

    markdown: str
    panels: list[PanelReport] = field(default_factory=list)

    @property
    def errors(self) -> list[QueryError]:
        """All per-panel query errors (fatal errors are raised, not collected)."""
        return [p.error for p in self.panels if p.error is not None]
