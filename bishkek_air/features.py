"""Turn hourly series into (issue time, lead) rows without looking ahead."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .fetch import WEATHER

LEADS = np.arange(1, 49)
ISSUE_HOURS = (0, 6, 12, 18)  # UTC
CALENDAR = ["hour", "doy_sin", "doy_cos", "weekday"]
WX = ["temperature_2m", "relative_humidity_2m", "surface_pressure", "precipitation",
      "wind_speed_10m", "wind_u", "wind_v", "temp_24h", "wind_24h", "precip_24h",
      "pressure_change_24h"]
LAGS = ["last", "mean_3h", "mean_24h", "same_hour", "lead"]


def hourly(df: pd.DataFrame) -> pd.DataFrame:
    df = df.set_index("time").sort_index()
    return df.reindex(pd.date_range(df.index.min(), df.index.max(), freq="h"))


def clean_pm(df: pd.DataFrame) -> pd.Series:
    """Remove readings that are not measurements (evidence in docs/DATA_QUALITY.md).

    * -999 means missing; small negatives are instrument noise around zero.
    * The monitor reports whole numbers. Between 2023-03 and 2025-01 about a third
      of the values are fractional, near 1 ug/m3 whatever the neighbouring hours
      say, so they carry no information and are treated as missing.
    """
    s = hourly(df)["pm25"].astype(float)
    s = s.where((s > -10) & (s <= 985) & (s % 1 == 0))
    return s.clip(lower=0)


def merge_feeds(main: pd.Series, other: pd.Series) -> pd.Series:
    """Fill gaps in one feed of the monitor from its second feed.

    The second feed is labelled one hour later in some months. The offset is
    measured month by month, and a month is used only if the feeds then agree.
    """
    out = [main]
    for _, part in other.dropna().groupby(other.dropna().index.strftime("%Y-%m")):
        best, share = None, 0.0
        for shift in (0, -1):
            moved = part.copy()
            moved.index = moved.index + pd.Timedelta(hours=shift)
            both = pd.concat([main, moved], axis=1, join="inner").dropna()
            same = float((both.iloc[:, 0] == both.iloc[:, 1]).mean()) if len(both) >= 48 else 0.0
            if same > share:
                best, share = moved, same
        if share >= 0.9:
            out.append(best)
    joined = pd.concat(out)
    joined = joined[joined.notna()]
    joined = joined[~joined.index.duplicated()].sort_index()
    return joined.reindex(pd.date_range(joined.index.min(), joined.index.max(), freq="h"))


def weather_features(df: pd.DataFrame) -> pd.DataFrame:
    w = hourly(df)
    w.columns = [c.removesuffix("_previous_day2") for c in w.columns]
    w = w[WEATHER].copy()
    rad = np.deg2rad(w.pop("wind_direction_10m"))
    w["wind_u"] = -w["wind_speed_10m"] * np.sin(rad)
    w["wind_v"] = -w["wind_speed_10m"] * np.cos(rad)
    w["temp_24h"] = w["temperature_2m"].rolling(24, min_periods=18).mean()
    w["wind_24h"] = w["wind_speed_10m"].rolling(24, min_periods=18).mean()
    w["precip_24h"] = w["precipitation"].rolling(24, min_periods=18).sum()
    w["pressure_change_24h"] = w["surface_pressure"].diff(24)
    return w


def calendar(times: pd.DatetimeIndex) -> pd.DataFrame:
    local = times.tz_convert("Asia/Bishkek")
    angle = 2 * np.pi * local.day_of_year / 365.25
    return pd.DataFrame({"hour": local.hour, "doy_sin": np.sin(angle),
                         "doy_cos": np.cos(angle), "weekday": local.day_of_week})


def make_rows(pm: pd.Series, weather: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
    """One row per issue time and lead. PM inputs use only hours <= issue time."""
    issues = pd.date_range(start, end, freq="h", tz="UTC", inclusive="left")
    issues = issues[issues.hour.isin(ISSUE_HOURS)]
    past = pd.DataFrame({
        "last": pm.ffill(limit=3),
        "mean_3h": pm.rolling(3, min_periods=1).mean(),
        "mean_24h": pm.rolling(24, min_periods=6).mean(),
    }).reindex(issues)
    n = len(LEADS)
    rows = past.loc[past.index.repeat(n)].reset_index(drop=True)
    rows["issue"] = issues.repeat(n)
    rows["lead"] = np.tile(LEADS, len(issues))
    rows["time"] = rows["issue"] + pd.to_timedelta(rows["lead"], unit="h")
    # Latest already-observed value at the same clock hour: 24 h or 48 h before target.
    back = np.where(rows["lead"] <= 24, 24, 48)
    rows["same_hour"] = pm.reindex(rows["time"] - pd.to_timedelta(back, unit="h")).to_numpy()
    times = pd.DatetimeIndex(rows["time"])
    rows["y"] = pm.reindex(times).to_numpy()
    return pd.concat([rows, calendar(times),
                      weather.reindex(times).reset_index(drop=True)], axis=1)
