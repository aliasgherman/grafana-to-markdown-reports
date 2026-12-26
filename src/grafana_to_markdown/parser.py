"""Parse Grafana dashboard JSON into panel info (legacy + v2 schemas).

* Legacy schema: top-level ``panels`` list (rows may nest panels).
* v2 schema (``dashboard.grafana.app/v2``): ``spec.elements`` mapping of
  panel objects with ``data.spec.queries[].spec.query.spec.rawSql``.

Parse failures raise :class:`~grafana_to_markdown.errors.DashboardParseError`
instead of printing and returning ``([], [])``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import DashboardParseError

_TZ_PAIR = re.compile(r",\s*(['\"])\+\d{2}:\d{2}\1\s*,\s*(['\"])\+\d{2}:\d{2}\2")


def replace_timezone_conversions(sql: str | None) -> str | None:
    """Normalize ``CONVERT_TZ(x, '+03:00', '+00:00')`` offset pairs to UTC+0."""
    if sql is None:
        return None
    return _TZ_PAIR.sub(r", '+00:00', '+00:00'", sql)


@dataclass
class PanelDetails:
    p_type: str | None
    p_title: str | None
    p_datasource: dict | None
    p_targets: list | None
    p_queries: list[str | None]
    p_content: str | None = None
    p_desc: str | None = None


def load_json_file_as_dict(filepath: str | Path) -> dict[str, Any]:
    """Load a JSON file, raising :class:`DashboardParseError` on any failure."""
    try:
        return json.loads(Path(filepath).read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise DashboardParseError(f"Dashboard file not found: {filepath}") from e
    except json.JSONDecodeError as e:
        raise DashboardParseError(f"Invalid JSON in {filepath}: {e}") from e
    except OSError as e:
        raise DashboardParseError(f"Could not read {filepath}: {e}") from e


def get_dashboard_variables(db_json: dict[str, Any]) -> list[str]:
    """Variable names defined by the dashboard (legacy + v2)."""
    if not isinstance(db_json, dict):
        return []
    if "spec" in db_json and isinstance(db_json["spec"], dict):
        names: list[str] = []
        for v in db_json["spec"].get("variables") or []:
            vspec = v.get("spec", v) if isinstance(v, dict) else v
            if isinstance(vspec, dict) and vspec.get("name"):
                names.append(str(vspec["name"]))
        return names
    return [
        str(v["name"])
        for v in (db_json.get("templating") or {}).get("list", []) or []
        if isinstance(v, dict) and v.get("name")
    ]


def _queries_from_targets(panel: dict[str, Any], replace_timezones: bool) -> list[str | None]:
    queries: list[str | None] = []
    for target in panel.get("targets") or []:
        raw = target.get("rawSql") if isinstance(target, dict) else None
        queries.append(replace_timezone_conversions(raw) if replace_timezones else raw)
    return queries


def _legacy_panel(panel: dict[str, Any], replace_timezones: bool) -> PanelDetails:
    return PanelDetails(
        p_type=panel.get("type"),
        p_title=panel.get("title"),
        p_datasource=panel.get("datasource"),
        p_targets=panel.get("targets"),
        p_queries=_queries_from_targets(panel, replace_timezones),
        p_content=(panel.get("options") or {}).get("content", ""),
        p_desc=panel.get("description"),
    )


def _v2_panel(panel_id: str, spec: dict[str, Any], replace_timezones: bool) -> PanelDetails:
    queries: list[str | None] = []
    query_group = (spec.get("data") or {}).get("spec", {}) or {}
    for q in query_group.get("queries", []) or []:
        raw = q.get("spec", {}).get("query", {}).get("spec", {}).get("rawSql")
        queries.append(replace_timezone_conversions(raw) if replace_timezones else raw)
    viz_spec = (spec.get("vizConfig") or {}).get("spec", {}) or {}
    return PanelDetails(
        p_type=viz_spec.get("group") or spec.get("kind"),
        p_title=spec.get("title") or panel_id,
        p_datasource=None,
        p_targets=None,
        p_queries=queries,
        p_content=viz_spec.get("content") or spec.get("content") or "",
        p_desc=spec.get("description"),
    )


def get_all_panel_info(
    json_file_path: str | Path, replace_timezones: bool = True
) -> tuple[list[PanelDetails], list[str]]:
    """Return ``(panels, variable_names)`` for a dashboard JSON file."""
    data = load_json_file_as_dict(json_file_path)
    if "spec" in data and isinstance(data["spec"], dict):
        panels = [
            _v2_panel(panel_id, (obj or {}).get("spec", {}) or {}, replace_timezones)
            for panel_id, obj in (data["spec"].get("elements") or {}).items()
            if isinstance(obj, dict)
        ]
    else:
        raw_panels = data.get("panels")
        if not isinstance(raw_panels, list):
            raise DashboardParseError(f"No 'panels' list in dashboard JSON: {json_file_path}")
        panels = []
        for panel in raw_panels:
            nested = panel.get("panels") if isinstance(panel, dict) else None
            if nested:
                panels.extend(_legacy_panel(sub, replace_timezones) for sub in nested)
            else:
                panels.append(_legacy_panel(panel, replace_timezones))
    if not panels:
        raise DashboardParseError(f"No panels found in dashboard JSON: {json_file_path}")
    return panels, get_dashboard_variables(data)
