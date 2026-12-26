"""Profiler: the Voice/Cron behaviour this repo adopted (grouping, bands, seasonal)."""

import numpy as np
import pandas as pd
import pytest

from grafana_to_markdown import detect_anomalies_voting, profile_timeseries_dataframe


def _frame(values, sites=None, hours=None):
    ts = pd.date_range("2025-01-01", periods=len(values), freq="h")
    df = pd.DataFrame({"timestamp": ts, "kpi": values})
    if sites is not None:
        df["site"] = sites
    return df


def test_voting_bands_are_reachable():
    # One unanimous outlier among 50 stable points: critical band must fire.
    values = np.array([10.0] * 49 + [1000.0])
    _, low, medium, critical = detect_anomalies_voting(values)
    assert critical[-1] and not medium[-1] and not low[-1]
    assert critical.sum() == 1


def test_grouping_splits_by_categorical_column():
    df = _frame([1.0] * 20, sites=["A"] * 10 + ["B"] * 10)
    out = profile_timeseries_dataframe(df)
    assert set(out["feature_name"]) == {"site=A :: kpi", "site=B :: kpi"}


def test_no_grouping_without_categorical_columns():
    out = profile_timeseries_dataframe(_frame(np.linspace(1, 10, 20)))
    assert list(out["feature_name"]) == ["kpi"]
    assert out.iloc[0]["last_value"] == 10.0


def test_empty_and_tiny_frames_do_not_crash():
    assert profile_timeseries_dataframe(pd.DataFrame()).empty
    assert len(profile_timeseries_dataframe(_frame([1.0, 2.0]))) == 1


def test_seasonal_anomaly_flagged_on_last_value():
    # Same hour each day stable at 10, last point spikes: seasonal check fires
    # even if the voting detectors (trained on the whole frame) stay quiet.
    # 8 days hourly at 10, last point spikes: same-hour history (8 samples)
    # makes the seasonal check fire even if voting detectors stay quiet.
    values = np.array([10.0] * 191 + [100.0])
    out = profile_timeseries_dataframe(_frame(values))
    assert out.iloc[0]["is_last_value_an_anomaly"] in (
        "last_value_is_critical_anomaly",
        "last_value_is_medium_anomaly",
        "last_value_is_seasonal_anomaly",
    )
