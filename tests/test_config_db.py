import os

import pytest

from grafana_to_markdown import ConfigurationError, DatabaseConfig
from grafana_to_markdown.db import build_connection_string, read_table


def test_from_env_requires_credentials(monkeypatch):
    for key in ("GRAFANA_MD_DB_USER", "GRAFANA_MD_DB_PASSWORD", "GRAFANA_MD_DB_HOST"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ConfigurationError):
        DatabaseConfig.from_env()


def test_from_env_and_url_quoting(monkeypatch):
    monkeypatch.setenv("GRAFANA_MD_DB_USER", "u")
    monkeypatch.setenv("GRAFANA_MD_DB_PASSWORD", "p@ss/w")
    monkeypatch.setenv("GRAFANA_MD_DB_HOST", "db.local")
    cfg = DatabaseConfig.from_env()
    assert cfg.port == 3306
    assert build_connection_string(cfg, "huw") == "mysql+pymysql://u:p%40ss%2Fw@db.local:3306/huw"


def test_executor_failure_becomes_query_error():
    from grafana_to_markdown.errors import QueryError

    def bad(query, database):
        raise RuntimeError("dead")

    with pytest.raises(QueryError):
        read_table("SELECT 1", "db", executor=bad)
