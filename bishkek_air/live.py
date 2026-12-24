"""Make the current 48-hour forecast and write site/forecast.json.

Run hourly. The sensor API has no history, so each run adds a reading to
log/sensor.csv. Once 12 of the last 24 hours are there, the weather-based forecast
is shifted to the measured level (city.py). Until then it is published unshifted
and marked as such.
"""
from __future__ import annotations

import csv
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .city import MIN_HOURS, base_model, shift
from .evaluate import RESULTS
from .features import calendar, weather_features
from .fetch import LAT, LON, WEATHER, get

ROOT = Path(__file__).resolve().parent.parent
SENSOR = 217674
SENSOR_URL = f"https://api.airgradient.com/public/api/v1/world/locations/{SENSOR}/measures/current"


def current_weather() -> pd.DataFrame:
    r = get("https://api.open-meteo.com/v1/forecast",
            {"latitude": LAT, "longitude": LON, "hourly": ",".join(WEATHER),
             "past_days": 2, "forecast_days": 4, "timezone": "UTC"}).json()
    df = pd.DataFrame(r["hourly"])
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return df


def read_sensor() -> dict | None:
    """Latest raw reading, or None. A broken sensor must not stop the forecast."""
    try:
        d = get(SENSOR_URL, tries=2).json()
        age = datetime.now(UTC) - datetime.fromisoformat(d["timestamp"])
        if d["pm02"] is None or age.total_seconds() > 3 * 3600:
            return None
        return {"time": d["timestamp"], "pm25_raw": d["pm02"], "name": d["publicLocationName"]}
    except Exception as e:  # noqa: BLE001 - reported, and the page shows "no data"
        print("sensor unavailable:", e)
        return None


def append(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(header)
        w.writerows(rows)


def recent_gap(readings: pd.DataFrame, base: pd.Series, now: pd.Timestamp) -> float | None:
    """Mean log gap between readings and model over the last 24 hours, if enough hours exist."""
    t = pd.to_datetime(readings["time"], utc=True, format="ISO8601").dt.floor("h")
    hours = readings["pm25_raw"].groupby(t.to_numpy()).mean()
    hours.index = pd.DatetimeIndex(hours.index, tz="UTC") if hours.index.tz is None else hours.index
    hours = hours[(hours.index > now - pd.Timedelta(hours=24)) & (hours.index <= now)]
    if len(hours) < MIN_HOURS:
        return None
    return float((np.log1p(hours) - np.log1p(base.reindex(hours.index))).mean())


def main() -> None:
    city = json.loads((RESULTS / "city.json").read_text(encoding="utf-8"))
    now = pd.Timestamp.now(tz="UTC").floor("h")
    times = pd.date_range(now - pd.Timedelta(hours=23), now + pd.Timedelta(hours=48), freq="h")
    wx = weather_features(current_weather()).reindex(times).reset_index(drop=True)
    if wx["temperature_2m"].isna().any():
        raise RuntimeError("weather forecast does not cover the next 48 hours")
    base = pd.Series(base_model()(pd.concat([calendar(times), wx], axis=1)), index=times)

    sensor, log = read_sensor(), ROOT / "log" / "sensor.csv"
    if sensor:
        append(log, ["time", "pm25_raw"], [[sensor["time"], sensor["pm25_raw"]]])
    gap = recent_gap(pd.read_csv(log), base, now) if log.exists() else None
    ahead = base[base.index > now]
    pred = ahead.to_numpy()
    if gap is not None:
        pred = shift(pred, gap, np.arange(1, 49), city["carry_live"])
    pred = np.round(pred, 1)

    method = "base" if gap is None else "shifted"
    out = {"issued": now.isoformat(), "shifted": gap is not None, "sensor": sensor,
           "typical_error": city["test"]["all"]["scores"][method]["mae"],
           "hours": [{"time": t.isoformat(), "pm25": float(v)} for t, v in zip(ahead.index, pred)]}
    (ROOT / "site" / "forecast.json").write_text(json.dumps(out) + "\n", encoding="utf-8")
    # Keep one forecast per six hours, so anyone can score us later.
    path, slot = ROOT / "log" / "forecasts.csv", now.floor("6h")
    logged = pd.to_datetime(pd.read_csv(path)["issued"], utc=True).max() if path.exists() else None
    if logged is None or logged < slot:
        append(path, ["issued", "time", "pm25", "method"],
               [[now.isoformat(), t.isoformat(), v, method] for t, v in zip(ahead.index, pred)])
    print(json.dumps(out)[:400])


if __name__ == "__main__":
    main()
