# Contributing

## Setup

```bash
uv sync --all-extras   # installs the package + pytest
```

## Tests

```bash
uv run pytest -q       # no database needed: tests use fake executors
```

Please add a test for any behaviour change. If you add a datasource type, cover
it with a fixture dashboard and say so in the PR — the parser currently
extracts only `rawSql` (see **Limitations** in `README.md`).

## Rules

- Never commit credentials, real `.env` files, or production dashboard JSON
  containing internal schema/table names. Use `grafana_json/` fixtures only
  after scrubbing them.
- No secrets in git history: if a credential ever lands in a commit, rotate it
  (history rewrite does not un-publish it).
- Keep the public API (`grafana_to_markdown.__init__.__all__`) stable within a
  major version; bump the version in `pyproject.toml` on changes.
