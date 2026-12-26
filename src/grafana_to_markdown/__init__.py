"""Grafana dashboard JSON + database -> Markdown reports for LLMs.

Public API::

    from grafana_to_markdown import generate_report, get_markdown_report
    from grafana_to_markdown import DatabaseConfig, ExportFormat
    from grafana_to_markdown import profile_timeseries_dataframe, get_all_panel_info

Layers: ``parser``/``query``/``db``/``profiler`` are usable independently
(e.g. callers that need raw/profiled frames instead of Markdown);
``report.generate_report`` composes them.  See README.md.
"""

from .config import DatabaseConfig
from .errors import (
    ConfigurationError,
    DashboardParseError,
    GrafanaMdError,
    MissingVariableError,
    PanelReport,
    PanelStatus,
    QueryError,
    ReportResult,
)
from .parser import PanelDetails, get_all_panel_info, get_dashboard_variables, replace_timezone_conversions
from .profiler import (
    DATE_TIME_POSSIBLE_FIELDS,
    detect_anomalies_voting,
    detect_latest_seasonal_anomaly,
    profile_timeseries_dataframe,
    smart_round,
)
from .query import replace_grafana_time_filter
from .report import DEFAULT_SKIP_PROFILING, ExportFormat, generate_report, get_markdown_report, save_markdown

__all__ = [
    "DatabaseConfig", "GrafanaMdError", "DashboardParseError",
    "MissingVariableError", "ConfigurationError", "QueryError",
    "PanelReport", "PanelStatus", "ReportResult",
    "PanelDetails", "get_all_panel_info", "get_dashboard_variables",
    "replace_timezone_conversions", "replace_grafana_time_filter",
    "profile_timeseries_dataframe", "detect_anomalies_voting",
    "detect_latest_seasonal_anomaly", "smart_round",
    "DATE_TIME_POSSIBLE_FIELDS",
    "ExportFormat", "DEFAULT_SKIP_PROFILING", "generate_report",
    "get_markdown_report", "save_markdown",
]

__version__ = "1.0.0"
