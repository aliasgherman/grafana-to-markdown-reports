# Changelog

## [Unreleased]

- Removed interactive variable prompting (`prompt_for_variables` / CLI
  `--variables prompt`): all dashboard variables must now be supplied
  upfront as a `known_variable_values` dict (CLI: `--variables` JSON file),
  otherwise `MissingVariableError` is raised before any query runs.
- Documented that `$__from` / `$__to` (and bare `$from` / `$to`) are not
  handled — only `$__timeFilter(field)` is rewritten.
- Added a detailed Python API reference to the README for consuming projects
  (e.g. Voice Agent MCP 2026 / Tite bot) that install this repo instead of
  vendoring a local copy.
- Made the package public-release ready: MIT license, project metadata/URLs,
  public docs (install, library API, limitations, publishing checklist).

## [1.0.0]

- `generate_report()` returns a `ReportResult` (Markdown + per-panel `PanelReport`s);
  typed errors (`GrafanaMdError` subclasses) instead of error strings.
- Dashboard parsing for legacy and Grafana v2 dashboard JSON.
- Timeseries profiling with group-aware anomaly voting.
- CLI (`grafana-to-md`) and environment-driven, credential-free configuration.
