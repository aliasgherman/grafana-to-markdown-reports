"""Database configuration.  No credentials are baked into this package.

Credentials come from explicit constructor arguments or the environment
(see ``.env.example``)::

    GRAFANA_MD_DB_USER, GRAFANA_MD_DB_PASSWORD, GRAFANA_MD_DB_HOST,
    GRAFANA_MD_DB_PORT (default 3306), GRAFANA_MD_DB_TYPE
    (default "mysql+pymysql:")

Pass a ``DatabaseConfig`` (or an executor callable / SQLAlchemy engine)
to :func:`grafana_to_markdown.report.generate_report`; if neither is given,
``DatabaseConfig.from_env()`` is used and a missing variable raises
:class:`~grafana_to_markdown.errors.ConfigurationError`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from .errors import ConfigurationError


@dataclass(frozen=True)
class DatabaseConfig:
    user: str
    password: str
    host: str
    port: int = 3306
    db_type: str = "mysql+pymysql:"

    @classmethod
    def from_env(cls, prefix: str = "GRAFANA_MD_DB_") -> "DatabaseConfig":
        def _req(key: str) -> str:
            value = os.environ.get(prefix + key, "").strip()
            if not value:
                raise ConfigurationError(
                    f"Missing database credential environment variable {prefix}{key}. "
                    "Set it (see .env.example) or pass a DatabaseConfig explicitly."
                )
            return value

        raw_port = os.environ.get(prefix + "PORT", "3306").strip()
        try:
            port = int(raw_port)
        except ValueError as e:
            raise ConfigurationError(f"{prefix}PORT must be an integer, got {raw_port!r}") from e
        return cls(
            user=_req("USER"),
            password=_req("PASSWORD"),
            host=_req("HOST"),
            port=port,
            db_type=os.environ.get(prefix + "TYPE", "mysql+pymysql:").strip() or "mysql+pymysql:",
        )
