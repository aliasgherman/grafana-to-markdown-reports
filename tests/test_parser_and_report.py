import json
from pathlib import Path

import pandas as pd
import pytest

from grafana_to_markdown import (
    DashboardParseError,
    ExportFormat,
    MissingVariableError,
    QueryError,
    generate_report,
    get_all_panel_info,
    get_markdown_report,
    replace_grafana_time_filter,
)

LEGACY = {
    "title": "T",
    "templating": {"list": [{"name": "SITE"}]},
    "panels": [
        {"type": "timeseries", "title": "KPI", "description": "d",
         "targets": [{"rawSql": "SELECT * FROM t WHERE $__timeFilter(ts) AND site='${SITE}'"}]},
        {"type": "text", "title": "Notes", "options": {"content": "hello"}},
    ],
}

V2 = {"spec": {"title": "V2", "variables": [{"spec": {"name": "X"}}],
               "elements": {"p1": {"spec": {"title": "P1", "data": {"spec": {
                   "queries": [{"spec": {"query": {"spec": {"rawSql": "SELECT 1"}}}}]}}}}}}}


@pytest.fixture()
def legacy(tmp_path: Path) -> Path:
    p = tmp_path / "dash.json"
    p.write_text(json.dumps(LEGACY), encoding="utf-8")
    return p


def test_legacy_and_v2_parsing(tmp_path, legacy):
    panels, variables = get_all_panel_info(legacy)
    assert variables == ["SITE"]
    assert panels[0].p_title == "KPI" and panels[0].p_queries[0].startswith("SELECT")
    assert panels[1].p_content == "hello"

    v2 = tmp_path / "v2.json"
    v2.write_text(json.dumps(V2), encoding="utf-8")
    panels, variables = get_all_panel_info(v2)
    assert (variables, panels[0].p_title, panels[0].p_queries) == (["X"], "P1", ["SELECT 1"])


def test_missing_file_raises_typed_error(tmp_path):
    with pytest.raises(DashboardParseError):
        get_all_panel_info(tmp_path / "nope.json")


def test_time_filter_rewrite():
    assert replace_grafana_time_filter("SELECT $__timeFilter(ts)", "2025-01-01", "2025-01-02") == \
        "SELECT ts BETWEEN '2025-01-01' AND '2025-01-02'"


def test_variable_substitution_escapes_single_quotes():
    from grafana_to_markdown.report import _substitute_variables
    assert _substitute_variables("SELECT * FROM t WHERE site=$SITE AND agg=${AGG}",
                                {"SITE": "O'Brien", "AGG": "x'y"}) == \
        "SELECT * FROM t WHERE site='O''Brien' AND agg='x''y'"
    # :raw stays verbatim by design
    assert _substitute_variables("IN (${IDS:raw})", {"IDS": "1,2"}) == "IN (1,2)"


def _executor_factory(df, fail_on=None):
    def executor(query, database):
        if fail_on and fail_on in query:
            raise RuntimeError("boom")
        return df
    return executor


def test_report_profiles_and_reports_text_panels(legacy):
    df = pd.DataFrame({"timestamp": pd.date_range("2025-01-01", periods=20, freq="h"),
                       "kpi": range(20)})
    result = generate_report("2025-01-01 00:00:00", "2025-01-02 00:00:00", legacy,
                             known_variable_values={"SITE": "S1"},
                             executor=_executor_factory(df))
    assert "## KPI" in result.markdown and "feature_name" in result.markdown
    assert "hello" in result.markdown
    assert result.errors == []


def test_missing_variable_is_fatal_not_an_error_string(legacy):
    with pytest.raises(MissingVariableError):
        generate_report("2025-01-01", "2025-01-02", legacy, executor=lambda q, d: pd.DataFrame())


def test_variables_are_upfront_and_no_prompting(legacy):
    # Missing a declared variable must fail before any query is executed,
    # and there is no prompt_for_variables escape hatch.
    calls = []
    def spy(query, database):
        calls.append(query)
        return pd.DataFrame()
    with pytest.raises(MissingVariableError):
        generate_report("2025-01-01", "2025-01-02", legacy, executor=spy)
    assert calls == []
    with pytest.raises(TypeError):
        generate_report("2025-01-01", "2025-01-02", legacy,
                        known_variable_values={"SITE": "S1"}, prompt_for_variables=True,
                        executor=lambda q, d: pd.DataFrame())


def test_panel_query_failure_is_collected_not_fatal(legacy):
    result = generate_report("2025-01-01", "2025-01-02", legacy,
                              known_variable_values={"SITE": "S1"},
                              executor=_executor_factory(pd.DataFrame(), fail_on="SELECT"))
    assert len(result.errors) == 1 and isinstance(result.errors[0], QueryError)
    assert "hello" in result.markdown  # text panel still rendered


def test_legacy_wrapper_returns_markdown_and_csv_format(legacy):
    df = pd.DataFrame({"timestamp": pd.date_range("2025-01-01", periods=20, freq="h"),
                        "kpi": range(20)})
    md = get_markdown_report("2025-01-01", "2025-01-02", legacy,
                             known_variable_values={"SITE": "S1"},
                             executor=_executor_factory(df))
    assert isinstance(md, str) and "## KPI" in md
    csv = generate_report("2025-01-01", "2025-01-02", legacy,
                          known_variable_values={"SITE": "S1"},
                          export_format=ExportFormat.CSV, executor=_executor_factory(df))
    assert "```csv" in csv.markdown
