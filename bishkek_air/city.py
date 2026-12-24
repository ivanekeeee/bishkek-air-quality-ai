"""Shift the weather-based forecast to the level sensors have just measured.

Weather explains the shape of a smog episode but not how dirty a given winter is.
At issue time the gap between the last 24 hours of readings and the model is
measured in log space, and part of it is carried forward. How much is learned on
Oct 2024 - Feb 2025 and tested on Jan - Mar 2026, against the city sensor network.
Network sensors are low-cost and uncorrected.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd

from .evaluate import FEATURES, RESULTS, fit, load, monitor, scores, skill_interval
from .features import ISSUE_HOURS, calendar, make_rows, weather_features

COLS = FEATURES["weather_only"]
MIN_SENSORS = 5
MIN_HOURS = 12
BASE_END = "2024-10-01"  # the base model never sees a period used to learn the shift


def base_model() -> Callable:
    pm = monitor()
    rows = make_rows(pm, weather_features(load("era5")), str(pm.index.min().date()), BASE_END)
    target = json.loads((RESULTS / "evaluation.json").read_text(encoding="utf-8"))["chosen_target"]
    return fit(rows[rows["time"] < BASE_END], COLS, target["weather_only"])


def paired(base: Callable) -> pd.DataFrame:
    """Network median beside the base forecast made from two-day-old weather forecasts."""
    net = load("network").set_index("time")
    obs = net.loc[net["sensors"] >= MIN_SENSORS, "pm25"]
    wx = weather_features(load("forecast_d2")).reindex(obs.index)
    x = pd.concat([calendar(obs.index), wx.reset_index(drop=True)], axis=1)
    out = pd.DataFrame({"y": obs, "base": base(x)})
    return out[wx["temperature_2m"].notna()]


def issue_rows(d: pd.DataFrame) -> pd.DataFrame:
    """One row per issue time and lead; the gap uses readings up to the issue time only."""
    full = d.reindex(pd.date_range(d.index.min(), d.index.max(), freq="h"))
    gap = (np.log1p(full["y"]) - np.log1p(full["base"])).rolling(24, min_periods=MIN_HOURS).mean()
    mean24 = full["y"].rolling(24, min_periods=MIN_HOURS).mean()
    parts = []
    for lead in range(1, 49):
        ahead = full.shift(-lead)
        parts.append(pd.DataFrame({
            "issue": full.index, "lead": lead, "y": ahead["y"].to_numpy(),
            "base": ahead["base"].to_numpy(), "gap": gap.to_numpy(),
            "mean_last_24h": mean24.to_numpy(),
            "same_hour": full["y"].shift(24 - lead if lead <= 24 else 48 - lead).to_numpy()}))
    rows = pd.concat(parts, ignore_index=True)
    return rows[rows["issue"].dt.hour.isin(ISSUE_HOURS)].dropna()


def learn(rows: pd.DataFrame) -> dict:
    """Share of the gap to carry forward, separately for day one and day two."""
    out = {}
    for name, part in (("day1", rows[rows["lead"] <= 24]), ("day2", rows[rows["lead"] > 24])):
        miss = np.log1p(part["y"]) - np.log1p(part["base"])
        out[name] = float(np.clip((miss * part["gap"]).sum() / (part["gap"] ** 2).sum(), 0, 1))
    return out


def shift(base, gap, lead, carry: dict) -> np.ndarray:
    share = np.where(np.asarray(lead) <= 24, carry["day1"], carry["day2"])
    return np.expm1(np.log1p(np.asarray(base)) + share * np.asarray(gap)).clip(0)


def main() -> None:
    rows = issue_rows(paired(base_model()))
    train = rows[rows["issue"] < "2025-04-01"]
    test = rows[rows["issue"] >= "2026-01-01"].copy()
    carry = learn(train)
    test["shifted"] = shift(test["base"], test["gap"], test["lead"], carry)
    methods = ["shifted", "base", "mean_last_24h", "same_hour"]
    out: dict[str, Any] = {"learned_on": [str(train["issue"].min()), str(train["issue"].max()), len(train)],
           "tested_on": [str(test["issue"].min()), str(test["issue"].max()), len(test)],
           "carry_tested": carry, "test": {}}
    for name, part in {"all": test, "day1": test[test["lead"] <= 24], "day2": test[test["lead"] > 24]}.items():
        table = {m: {k: round(v, 3) for k, v in scores(part["y"], part[m]).items()} for m in methods}
        best = min(methods[2:], key=lambda m: table[m]["mae"])
        out["test"][name] = {"rows": len(part), "issues": int(part["issue"].nunique()),
                             "mean_pm25": round(float(part["y"].mean()), 1), "scores": table,
                             "best_simple_baseline": best,
                             "mae_reduction_95ci": skill_interval(part, "shifted", best)}
        print(name, {k: v for k, v in out["test"][name].items() if k != "scores"})
        print(pd.DataFrame(table).T.to_string())
    out["carry_live"] = learn(rows)  # both winters, for the live forecast only
    print(out["learned_on"], out["tested_on"], carry, out["carry_live"])
    (RESULTS / "city.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
