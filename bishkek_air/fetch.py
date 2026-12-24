"""Download open data. No API keys are needed.

PM2.5: US Embassy Bishkek monitor, both feeds (OpenAQ locations 8827 and 8225),
from the public OpenAQ archive. Weather and CAMS: Open-Meteo.
"""
from __future__ import annotations

import gzip
import io
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

ARCHIVE = "https://openaq-data-archive.s3.amazonaws.com"
STATION, STATION_ALT = 8827, 8225
NETWORK_2024 = [2812579, 2812584, 2812617, 2812633, 2812640, 2812677, 2812708, 2812732,
                2812735, 2812748, 2812762, 2812763, 2812771, 2812814]
NETWORK_2026 = list(range(6197927, 6197967, 3))
LAT, LON = 42.8276, 74.5838
DATA = Path(__file__).resolve().parent.parent / "data"
WEATHER = [
    "temperature_2m", "relative_humidity_2m", "surface_pressure",
    "precipitation", "wind_speed_10m", "wind_direction_10m",
]


def get(url: str, params: dict | None = None, tries: int = 5) -> requests.Response:
    for attempt in range(tries):
        try:
            r = requests.get(url, params=params, timeout=60)
            if r.status_code != 429 and r.status_code < 500:
                r.raise_for_status()
                return r
        except (requests.ConnectionError, requests.Timeout):
            if attempt == tries - 1:
                raise
        time.sleep(2 ** attempt)
    raise RuntimeError(f"gave up on {url}")


def list_keys(station: int, year: int, month: int | None = None) -> list[str]:
    prefix = f"records/csv.gz/locationid={station}/year={year}/"
    if month:
        prefix += f"month={month:02d}/"
    text = get(f"{ARCHIVE}/", {"list-type": 2, "prefix": prefix, "max-keys": 1000}).text
    return re.findall(r"<Key>([^<]+)</Key>", text)


def fetch_station(station: int = STATION, years=range(2019, 2026)) -> pd.DataFrame:
    """Raw hourly PM2.5 exactly as archived, in UTC. Cleaning is in features.py."""
    with ThreadPoolExecutor(24) as pool:
        keys = [k for ks in pool.map(lambda y: list_keys(station, y), years) for k in ks]
        blobs = list(pool.map(lambda k: get(f"{ARCHIVE}/{k}").content, keys))
    df = pd.concat(pd.read_csv(io.BytesIO(gzip.decompress(b))) for b in blobs)
    df = df[df["parameter"] == "pm25"]
    # Refuse to mix in a wrong station: the box is Bishkek and its surroundings.
    if not (df["lat"].between(42.6, 43.1).all() and df["lon"].between(74.2, 75.0).all()):
        raise ValueError(f"station {station} is not in Bishkek")
    out = pd.DataFrame({"time": pd.to_datetime(df["datetime"], utc=True), "pm25": df["value"]})
    return out.drop_duplicates("time").sort_values("time").reset_index(drop=True)


def fetch_network() -> pd.DataFrame:
    """Hourly median of low-cost Clarity sensors inside the city, and how many reported.

    The network was re-registered under new ids in 2026, hence two station lists.
    """
    wanted = [(i, y, m) for i in NETWORK_2024 for y, m in
              [(2024, 10), (2024, 11), (2024, 12), (2025, 1), (2025, 2)]]
    wanted += [(i, 2026, m) for i in NETWORK_2026 for m in (1, 2, 3)]
    with ThreadPoolExecutor(32) as pool:
        keys = [k for ks in pool.map(lambda a: list_keys(*a), wanted) for k in ks]
        blobs = list(pool.map(lambda k: get(f"{ARCHIVE}/{k}").content, keys))
    df = pd.concat(pd.read_csv(io.BytesIO(gzip.decompress(b))) for b in blobs)
    df = df[(df["parameter"] == "pm25") & df["value"].between(0, 2000)
            & df["lat"].between(42.80, 42.93) & df["lon"].between(74.48, 74.72)]
    df["time"] = pd.to_datetime(df["datetime"], utc=True).dt.floor("h")
    by_station = df.groupby(["time", "location_id"])["value"].mean().unstack()
    return pd.DataFrame({"pm25": by_station.median(axis=1).round(2),
                         "sensors": by_station.notna().sum(axis=1)}).reset_index()


def open_meteo(url: str, variables: list[str], start: str, end: str, **extra) -> pd.DataFrame:
    r = get(url, {"latitude": LAT, "longitude": LON, "start_date": start, "end_date": end,
                  "hourly": ",".join(variables), "timezone": "UTC", **extra}).json()
    df = pd.DataFrame(r["hourly"])
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return df


def main(only: list[str]) -> None:
    """Fetch everything, or only the named files."""
    DATA.mkdir(exist_ok=True)
    jobs = {
        "pm25": lambda: fetch_station(STATION),
        "pm25_alt": lambda: fetch_station(STATION_ALT),
        "network": fetch_network,
        # What the weather actually was (training only).
        "era5": lambda: open_meteo("https://archive-api.open-meteo.com/v1/archive",
                                   WEATHER, "2019-01-01", "2025-04-01"),
        # What was forecast two days earlier (evaluation, so no future leaks in).
        "forecast_d2": lambda: open_meteo(
            "https://previous-runs-api.open-meteo.com/v1/forecast",
            [f"{v}_previous_day2" for v in WEATHER], "2024-01-01", "2026-04-01"),
        "cams": lambda: open_meteo("https://air-quality-api.open-meteo.com/v1/air-quality",
                                   ["pm2_5"], "2022-08-04", "2025-04-01"),
    }
    jobs = {k: v for k, v in jobs.items() if not only or k in only}
    with ThreadPoolExecutor(6) as pool:
        for name, df in zip(jobs, pool.map(lambda f: f(), jobs.values())):
            df.to_csv(DATA / f"{name}.csv.gz", index=False)
            print(name, len(df), df["time"].min(), df["time"].max(),
                  df.isna().mean().round(3).to_dict())


if __name__ == "__main__":
    main(sys.argv[1:])
