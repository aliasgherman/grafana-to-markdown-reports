"""Database access: SQLAlchemy engines + ``read_table``.

No credentials are hardcoded.  Provide a
:class:`~grafana_to_markdown.config.DatabaseConfig` (or one built from the
environment), a ready SQLAlchemy ``Engine``, or an ``executor`` callable
``(query, database) -> DataFrame`` (for tests / custom transports).
All query failures raise :class:`~grafana_to_markdown.errors.QueryError`.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from urllib import parse

import pandas as pd
import sqlalchemy
from sqlalchemy import text
from sqlalchemy.engine import Engine

from .config import DatabaseConfig
from .errors import QueryError

Executor = Callable[[str, str | None], pd.DataFrame]

_engines: dict[tuple, Engine] = {}
_lock = threading.Lock()


def build_connection_string(config: DatabaseConfig, database: str) -> str:
    """Pure helper (unit-tested): URL for ``config``/``database``."""
    password = parse.quote_plus(config.password) if "mysql" in config.db_type.lower() else config.password
    return f"{config.db_type}//{config.user}:{password}@{config.host}:{config.port}/{database}"


def get_engine(config: DatabaseConfig, database: str) -> Engine:
    """Return a cached SQLAlchemy engine for ``config`` + ``database``."""
    key = (config.db_type, config.user, config.host, config.port, database)
    with _lock:
        if key not in _engines:
            _engines[key] = sqlalchemy.create_engine(
                build_connection_string(config, database),
                pool_pre_ping=True,
                pool_recycle=280,
                future=True,
            )
        return _engines[key]


def read_table(
    query: str,
    database: str | None = None,
    *,
    config: DatabaseConfig | None = None,
    engine: Engine | None = None,
    executor: Executor | None = None,
) -> pd.DataFrame:
    """Execute ``query`` against ``database`` and return a DataFrame.

    Exactly one of ``executor`` / ``engine`` / ``config`` should be given;
    ``config`` defaults to ``DatabaseConfig.from_env()``.  Raises
    :class:`QueryError` on any execution failure.
    """
    if executor is not None:
        try:
            return executor(query, database)
        except QueryError:
            raise
        except Exception as e:
            raise QueryError(f"Executor failed: {e}", query=query) from e
    if engine is None:
        if config is None:
            from .config import DatabaseConfig as _DC

            config = _DC.from_env()
        if database is None:
            database = _default_database(query)
        engine = get_engine(config, database)
    try:
        return pd.read_sql(text(query), con=engine)
    except Exception as e:
        raise QueryError(f"Query execution failed: {e}", query=query) from e


def _default_database(query: str) -> str:
    """Pick a database from the first schema-qualified ``FROM db.`table`` ref."""
    import re

    m = re.search(r"\bfrom\s+([`\w]+)\.`", query, re.IGNORECASE)
    if m:
        return m.group(1).strip("`")
    return "mysql"
