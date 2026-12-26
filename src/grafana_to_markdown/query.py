"""SQL rewriting for Grafana template functions."""

from __future__ import annotations

import re

_TIME_FILTER = re.compile(r"\$__timeFilter\(\s*([^)]+)\s*\)")
# convert_tz(x, '+03:00', ...) -> convert_tz(x, '+00:00', ...): the first
# argument is the value, the second is the source offset being converted
# *from*; normalising it to UTC+0 matches the raw stored data.
_CONVERT_TZ_FROM_03 = re.compile(r"convert_tz\(\s*([^,]+),\s*['\"]\+03:00['\"]\s*,", re.IGNORECASE)


def replace_grafana_time_filter(query: str, time_from: str, time_to: str) -> str:
    """Replace ``$__timeFilter(field)`` with ``field BETWEEN '...' AND '...'``."""
    result = _TIME_FILTER.sub(
        lambda m: f"{m.group(1).strip()} BETWEEN '{time_from}' AND '{time_to}'", query
    )
    return _CONVERT_TZ_FROM_03.sub(r"convert_tz(\1, '+00:00',", result)
