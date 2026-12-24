"""Make the current 48-hour forecast and write site/forecast.json.

Run hourly. Each run adds the live sensors to log/sensors.csv. Once 12 of the last
24 hours are there, the weather-based forecast is shifted to the city median
(city.py). Until then it is published unshifted and marked as such.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .city import MIN_HOURS, base_model, shift
from .evaluate import RESULTS
from .features import calendar, weather_features
from .fetch import LAT, LON, WEATHER, get

ROOT = Path(__file__).resolve().parent.parent
AIRGRADIENT = "https://api.airgradient.com/public/api/v1/world/locations/217674/measures/current"
COMMUNITY = "https://data.sensor.community/airrohr/v1/filter/area=42.87,74.59,15"
MIN_LIVE = 3  # sensors needed for a city median: districts differ too much for fewer
WEATHER_COPY = ROOT / "log" / "weather.csv"
MAX_WEATHER_AGE = pd.Timedelta(hours=12)
WINDS = [5, 8, 12, 20]  # km/h, for the "what if the wind picked up" slider


def current_weather() -> pd.DataFrame:
    r = get("https://api.open-meteo.com/v1/forecast",
            {"latitude": LAT, "longitude": LON, "hourly": ",".join([*WEATHER, "snowfall", "cloud_cover", "apparent_temperature"]),
             "past_days": 2, "forecast_days": 4, "timezone": "UTC"}).json()
    df = pd.DataFrame(r["hourly"])
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return df


def weather_or_copy(clock: pd.Timestamp, copy: Path = WEATHER_COPY) -> tuple[pd.DataFrame, pd.Timestamp]:
    """Weather and when it was fetched. If the service is down, use our last copy for up to 12 hours."""
    try:
        raw = current_weather()
    except (RuntimeError, OSError) as e:
        if not copy.exists():
            raise
        raw = pd.read_csv(copy, parse_dates=["time", "fetched"])
        fetched = raw["fetched"].iloc[0]
        if clock - fetched > MAX_WEATHER_AGE:
            raise
        print("weather unavailable, using the copy from", fetched, ":", e)
        return raw.drop(columns="fetched"), fetched
    copy.parent.mkdir(parents=True, exist_ok=True)
    raw.assign(fetched=clock).to_csv(copy, index=False)
    return raw, clock


def read_airgradient() -> list[dict]:
    d = get(AIRGRADIENT, tries=2).json()
    return [{"id": "ag217674", "time": pd.Timestamp(d["timestamp"]), "pm25": d["pm02"],
             "lat": d["latitude"], "lon": d["longitude"]}]


def read_community() -> list[dict]:
    """Outdoor sensors; the API returns the last five minutes, so average per place."""
    found: dict[int, dict] = {}
    for r in get(COMMUNITY, tries=2).json():
        value = next((float(v["value"]) for v in r["sensordatavalues"] if v["value_type"] == "P2"), None)
        # These sensors stop at 999.9, so that value means "off the scale" or a fault.
        if value is None or not 0 < value < 999 or r["location"]["indoor"]:
            continue
        place = found.setdefault(r["location"]["id"], {"values": [], "raw": r})
        place["values"].append(value)
    return [{"id": f"sc{i}", "time": pd.Timestamp(p["raw"]["timestamp"], tz="UTC"),
             "pm25": round(float(np.mean(p["values"])), 1),
             "lat": float(p["raw"]["location"]["latitude"]),
             "lon": float(p["raw"]["location"]["longitude"])} for i, p in found.items()]


def read_sensors(now: pd.Timestamp) -> list[dict]:
    """Fresh raw readings. A broken source must not stop the forecast."""
    out = []
    for source in (read_airgradient, read_community):
        try:
            out += [s for s in source() if s["pm25"] is not None and now - s["time"] < pd.Timedelta(hours=2)]
        except Exception as e:  # noqa: BLE001 - reported, and the page shows fewer sensors
            print(source.__name__, "unavailable:", e)
    return out


def append(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(header)
        w.writerows(rows)


def city_median(log: pd.DataFrame) -> pd.Series:
    """Hourly median over sensors, only for hours when enough of them reported."""
    hour = pd.to_datetime(log["time"], utc=True, format="ISO8601").dt.floor("h").rename("hour")
    table = log.groupby([hour, "id"])["pm25"].mean().unstack()
    return table.median(axis=1)[table.notna().sum(axis=1) >= MIN_LIVE]


def recent_gap(observed: pd.Series, base: pd.Series, now: pd.Timestamp) -> float | None:
    """Mean log gap between readings and model over the last 24 hours, if enough hours exist."""
    hours = observed[(observed.index > now - pd.Timedelta(hours=24)) & (observed.index <= now)]
    if len(hours) < MIN_HOURS:
        return None
    return float((np.log1p(hours) - np.log1p(base.reindex(hours.index))).mean())


def self_check(forecasts: pd.DataFrame, observed: pd.Series, now: pd.Timestamp) -> list[dict]:
    """Last 48 hours: what we published beforehand beside what the sensors then showed."""
    f = forecasts.assign(time=pd.to_datetime(forecasts["time"], utc=True),
                         issued=pd.to_datetime(forecasts["issued"], utc=True))
    f = f[(f["time"] <= now) & (f["time"] > now - pd.Timedelta(hours=48))]
    f = f.sort_values("issued").drop_duplicates("time", keep="last").set_index("time").sort_index()
    both = f.join(observed.rename("seen"), how="inner")
    return [{"time": t.isoformat(), "said": float(r["pm25"]), "seen": round(float(r["seen"]), 1)}
            for t, r in both.iterrows()]


def main() -> None:
    city = json.loads((RESULTS / "city.json").read_text(encoding="utf-8"))
    clock = pd.Timestamp.now(tz="UTC")
    now = clock.floor("h")
    times = pd.date_range(now - pd.Timedelta(hours=23), now + pd.Timedelta(hours=48), freq="h")
    (raw, fetched), model = weather_or_copy(clock), base_model()

    def predict(weather: pd.DataFrame) -> pd.Series:
        wx = weather_features(weather).reindex(times).reset_index(drop=True)
        if wx["temperature_2m"].isna().any():
            raise RuntimeError("weather forecast does not cover the next 48 hours")
        return pd.Series(model(pd.concat([calendar(times), wx], axis=1)), index=times)

    base = predict(raw)
    log, sensors = ROOT / "log" / "sensors.csv", read_sensors(clock)
    append(log, ["time", "id", "pm25"], [[s["time"].isoformat(), s["id"], s["pm25"]] for s in sensors])
    observed = city_median(pd.read_csv(log))
    gap = recent_gap(observed, base, now)

    def publish(series: pd.Series) -> list[float]:
        ahead = series[series.index > now].to_numpy()
        if gap is not None:
            ahead = shift(ahead, gap, np.arange(1, 49), city["carry_live"])
        return [round(float(v), 1) for v in ahead]

    pred, ahead = publish(base), times[times > now]
    windy = []
    for w in WINDS:
        calm = raw["time"] > now
        windy.append(publish(predict(raw.assign(
            wind_speed_10m=raw["wind_speed_10m"].where(~calm, raw["wind_speed_10m"].clip(lower=w))))))

    path, slot = ROOT / "log" / "forecasts.csv", now.floor("6h")
    past = pd.read_csv(path) if path.exists() else None
    method = "base" if gap is None else "shifted"
    wx = raw.set_index("time").reindex(ahead)
    out = {"issued": now.isoformat(), "shifted": gap is not None,
           "weather_from": fetched.isoformat(),
           "typical_error": city["test"]["all"]["scores"][method]["mae"],
           "sensors": [{**s, "time": s["time"].isoformat()} for s in sensors],
           "check": self_check(past, observed, now) if past is not None else [],
           "whatif": {"winds": WINDS, "pm25": windy},
           "hours": [{"time": t.isoformat(), "pm25": v, "wind": round(float(r["wind_speed_10m"])),
                      "temp": round(float(r["temperature_2m"])),
                      "feels": round(float(r["apparent_temperature"])), "snow": float(r["snowfall"]),
                      "cloud": round(float(r["cloud_cover"]))}
                     for t, v, (_, r) in zip(ahead, pred, wx.iterrows())]}
    (ROOT / "site" / "forecast.json").write_text(json.dumps(out) + "\n", encoding="utf-8")
    # Keep one forecast per six hours, so anyone can score us later.
    if past is None or pd.to_datetime(past["issued"], utc=True).max() < slot:
        append(path, ["issued", "time", "pm25", "method"],
               [[now.isoformat(), t.isoformat(), v, method] for t, v in zip(ahead, pred)])
    print(len(sensors), "sensors; shifted:", gap is not None, "; checked hours:", len(out["check"]))


if __name__ == "__main__":
    main()
