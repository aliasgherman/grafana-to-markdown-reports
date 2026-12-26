"""Timeseries profiling: percentiles + multi-detector anomaly voting.

Ported from the improved Voice_Agent_MCP_2026 profiler (which superseded
this repo's original single-column version).  Differences that matter:

* **Group-aware**: non-numeric, non-datetime columns are treated as
  grouping keys, so a frame with ``SITE``/``CELL`` columns yields one
  profile row per ``group :: metric`` (e.g. ``CELL=FC6170-C1 :: KPI``),
  not one row per column.  A single site's spike no longer drowns in a
  network-wide average.
* **Reachable severity bands**: with 3 detectors, vote fractions are only
  0, 1/3, 2/3, 1 — so bands are ``critical >= 2/3``, ``medium >= 1/3``,
  ``low > 0``.  The original ``>= 0.75`` / ``>= 0.9`` thresholds made
  ``severe`` unreachable and ``critical`` unanimous-only.
* **Seasonal last-value check**: the latest point is additionally scored
  against the same weekday+hour history with a robust (median/MAD)
  z-score, so a value normal for the series but abnormal for its slot is
  flagged.

Output contract (one row per group x numeric column):
``feature_name, min, max, average, percentile_10/50/90, last_timestamp,
last_value, is_last_value_an_anomaly`` (``"last_value_is_critical_anomaly"``
| ``..._medium_...`` | ``..._low_...`` | ``"last_value_is_seasonal_anomaly"``
| ``"no"``), ``num_{critical,medium,low}_anomalies``,
``latest_{...}_anomaly`` (``"ts : value"`` or ``""``), and recent
``{critical,medium}_anomaly_{i}`` details.  Numeric fields are rounded to
4 significant digits via :func:`smart_round`.
"""

from __future__ import annotations

import math
import warnings

import numpy as np
import pandas as pd
from sklearn.covariance import EllipticEnvelope
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import StandardScaler

DATE_TIME_POSSIBLE_FIELDS: tuple[str, ...] = (
    "timestamp", "time", "date", "datetime", "dt",
    "day_time", "day_t", "processdate", "datetime_key",
)


def detect_anomalies_voting(
    values: np.ndarray,
    contamination: float = 0.01,
    random_state: int = 91,
    min_variance: float = 1e-8,
):
    """Vote IsolationForest + LocalOutlierFactor (+ EllipticEnvelope).

    Returns ``(anomaly_fraction, is_low, is_medium, is_critical)`` as
    mutually-exclusive boolean masks.
    """
    n = len(values)
    zeros = np.zeros(n, dtype=bool)
    if n < 10:
        return np.zeros(n), zeros, zeros, zeros

    X = values.reshape(-1, 1)
    Xs = StandardScaler().fit_transform(X)

    detectors: list = [
        IsolationForest(n_estimators=100, contamination=contamination,
                        random_state=random_state, n_jobs=-1),
        LocalOutlierFactor(contamination=contamination, novelty=True,
                           n_neighbors=min(20, n - 1)),
    ]
    if np.var(Xs) > min_variance:
        detectors.append(EllipticEnvelope(contamination=contamination, support_fraction=0.75))

    votes = []
    for detector in detectors:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                detector.fit(Xs)
                votes.append(detector.predict(Xs) == -1)
        except Exception:
            continue
    if not votes:
        return np.zeros(n), zeros, zeros, zeros

    anomaly_fraction = np.vstack(votes).mean(axis=0)
    is_critical = anomaly_fraction >= 2 / 3
    is_medium = (anomaly_fraction >= 1 / 3) & ~is_critical
    is_low = (anomaly_fraction > 0) & ~is_medium & ~is_critical
    return anomaly_fraction, is_low, is_medium, is_critical


def detect_latest_seasonal_anomaly(values, timestamps, min_history: int = 5, threshold: float = 3.5):
    """Robust z-score of the latest value vs. same weekday+hour history."""
    values = np.asarray(values, dtype=float)
    timestamps = pd.to_datetime(timestamps)
    if len(values) < min_history + 1:
        return False, None
    last_value = values[-1]
    last_ts = timestamps.iloc[-1]

    same_slot = ((timestamps.dt.day_of_week == last_ts.day_of_week)
                 & (timestamps.dt.hour == last_ts.hour)).to_numpy().copy()
    same_slot[-1] = False
    history = values[same_slot]
    if len(history) < min_history:  # fallback: same hour, any weekday
        same_hour = (timestamps.dt.hour == last_ts.hour).to_numpy().copy()
        same_hour[-1] = False
        history = values[same_hour]
    if len(history) < min_history:
        return False, None

    median = np.median(history)
    robust_std = 1.4826 * np.median(np.abs(history - median))
    if robust_std < 1e-8:
        robust_std = np.std(history)
    score = 0.0 if robust_std < 1e-8 and np.isclose(last_value, median) else (
        np.inf if robust_std < 1e-8 else abs(last_value - median) / robust_std
    )
    return score >= threshold, score


def auto_recognize_categorical_columns(df: pd.DataFrame, datetime_col: str) -> list[str]:
    """Non-numeric, non-datetime columns are treated as grouping keys."""
    return [
        col for col in df.columns
        if col != datetime_col
        and not pd.api.types.is_numeric_dtype(df[col])
        and not pd.api.types.is_datetime64_any_dtype(df[col])
    ]


def smart_round(x, significant_digits: int = 4):
    """Round to N significant digits (NaN/0 safe)."""
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return x
    if x == 0:
        return 0
    x = float(x)
    digits_after_decimal = significant_digits - int(math.floor(math.log10(abs(x)))) - 1
    return round(x, max(0, digits_after_decimal))


def _resolve_datetime_col(df: pd.DataFrame, fields: tuple[str, ...]) -> tuple[pd.DataFrame, str]:
    for col in df.columns:
        if str(col).lower() in fields:
            try:
                parsed = pd.to_datetime(df[col], errors="coerce")
                if parsed.notna().any():
                    df[col] = parsed
                    return df, col
            except Exception:
                pass
    df["_index_timestamp"] = pd.RangeIndex(len(df))
    return df, "_index_timestamp"


def profile_timeseries_dataframe(
    df: pd.DataFrame,
    contamination: float = 0.01,
    medium_anomalies_to_keep: int = 3,
    critical_anomalies_to_keep: int = 5,
    datetime_fields: tuple[str, ...] = DATE_TIME_POSSIBLE_FIELDS,
) -> pd.DataFrame:
    """One summary row per (group x numeric column). Empty frame -> empty DataFrame."""
    df = df.copy()
    df, datetime_col = _resolve_datetime_col(df, datetime_fields)

    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    if datetime_col in numeric_cols:
        numeric_cols.remove(datetime_col)

    categorical_cols = auto_recognize_categorical_columns(df, datetime_col)
    group_iterator = (
        df.groupby(categorical_cols, dropna=False, observed=True)
        if categorical_cols else [(None, df)]
    )

    summary_rows: list[dict] = []
    for group_key, group_df in group_iterator:
        group_df = group_df.sort_values(datetime_col)
        if categorical_cols:
            if not isinstance(group_key, tuple):
                group_key = (group_key,)
            group_label = ";".join(f"{c}={v}" for c, v in zip(categorical_cols, group_key))
        else:
            group_label = ""

        for col in numeric_cols:
            s = group_df[col].dropna()
            if s.empty:
                continue
            values = s.to_numpy()
            timestamps = group_df.loc[s.index, datetime_col]
            p10, p50, p90 = np.percentile(values, [10, 50, 90])
            _, low_mask, medium_mask, critical_mask = detect_anomalies_voting(
                values, contamination=contamination
            )
            low_ts, medium_ts, critical_ts = (timestamps[m].tolist() for m in (low_mask, medium_mask, critical_mask))
            low_vals, medium_vals, critical_vals = (values[m].tolist() for m in (low_mask, medium_mask, critical_mask))

            last_global_ts = timestamps.max()
            last_value = is_last_anomaly = None
            if not pd.isna(last_global_ts):
                last_idx = timestamps.idxmax()
                last_value = group_df.at[last_idx, col]
                positions = np.where(s.index == last_idx)[0]
                if len(positions):
                    pos = positions[0]
                    seasonal, _ = detect_latest_seasonal_anomaly(
                        values, timestamps.reset_index(drop=True)
                    )
                    if critical_mask[pos]:
                        is_last_anomaly = "last_value_is_critical_anomaly"
                    elif medium_mask[pos]:
                        is_last_anomaly = "last_value_is_medium_anomaly"
                    elif low_mask[pos]:
                        is_last_anomaly = "last_value_is_low_anomaly"
                    elif seasonal:
                        is_last_anomaly = "last_value_is_seasonal_anomaly"
                    else:
                        is_last_anomaly = "no"

            row: dict = {
                "feature_name": col if not group_label else f"{group_label} :: {col}",
                "min": values.min(), "max": values.max(), "average": values.mean(),
                "last_timestamp": last_global_ts, "last_value": last_value,
                "is_last_value_an_anomaly": is_last_anomaly,
                "percentile_10": p10, "percentile_50": p50, "percentile_90": p90,
                "num_critical_anomalies": int(np.sum(critical_mask)),
                "num_medium_anomalies": int(np.sum(medium_mask)),
                "num_low_anomalies": int(np.sum(low_mask)),
                "latest_critical_anomaly": (
                    f"{critical_ts[-1]} : {smart_round(critical_vals[-1])}" if critical_ts else ""
                ),
                "latest_medium_anomaly": (
                    f"{medium_ts[-1]} : {smart_round(medium_vals[-1])}" if medium_ts else ""
                ),
                "latest_low_anomaly": (
                    f"{low_ts[-1]} : {smart_round(low_vals[-1])}" if low_ts else ""
                ),
            }
            for prefix, ts_list, val_list, keep in (
                ("critical", critical_ts, critical_vals, critical_anomalies_to_keep),
                ("medium", medium_ts, medium_vals, medium_anomalies_to_keep),
            ):
                # Detail rows skip the most recent anomaly (covered by latest_*).
                for i, (ts, val) in enumerate(
                    list(zip(reversed(ts_list[-keep:]), reversed(val_list[-keep:]))) [1:]
                ):
                    row[f"{prefix}_anomaly_{i}"] = f"{ts} : {val}"
            for fld in ("min", "max", "average", "last_value", "percentile_10", "percentile_50", "percentile_90"):
                row[fld] = smart_round(row[fld])
            summary_rows.append(row)

    return pd.DataFrame(summary_rows)
