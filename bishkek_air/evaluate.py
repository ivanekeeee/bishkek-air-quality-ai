"""Train on the past, test on a later winter, and compare with simple baselines.

Train       up to 2023-12-31, using observed (ERA5) weather
Validation  2024-01-01 .. 2024-06-30, used for every modelling choice
Test        2024-07-01 .. 2025-03-31, scored once with the choices frozen

Validation and test use weather forecasts issued two days before the target hour.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from .features import CALENDAR, LAGS, WX, clean_pm, hourly, make_rows, merge_feeds, weather_features
from .fetch import DATA

RESULTS = Path(__file__).resolve().parent.parent / "results"
FEATURES = {"with_monitor": LAGS + CALENDAR + WX, "weather_only": CALENDAR + WX}
UNHEALTHY = 55.5  # ug/m3, start of the US EPA "Unhealthy" PM2.5 category


def load(name: str) -> pd.DataFrame:
    return pd.read_csv(DATA / f"{name}.csv.gz", parse_dates=["time"])


def monitor() -> pd.Series:
    return merge_feeds(clean_pm(load("pm25")), clean_pm(load("pm25_alt")))


def new_model(loss: str = "squared_error", **kw) -> HistGradientBoostingRegressor:
    return HistGradientBoostingRegressor(loss=loss, max_iter=300, learning_rate=0.05,
                                         min_samples_leaf=200, l2_regularization=1.0,
                                         random_state=0, **kw)


def fit(rows: pd.DataFrame, cols: list[str], target: str):
    rows = rows.dropna(subset=["y"])
    if "lead" not in cols:  # inputs depend on the target hour only, so skip repeats
        rows = rows.drop_duplicates("time")
    m = new_model("absolute_error" if target == "mae" else "squared_error")
    y = np.log1p(rows["y"]) if target == "log" else rows["y"]
    m.fit(rows[cols], y)
    return lambda x: np.clip(np.expm1(m.predict(x[cols])) if target == "log"
                             else m.predict(x[cols]), 0, None)


def climatology(pm: pd.Series, rows: pd.DataFrame) -> np.ndarray:
    local = pm.index.tz_convert("Asia/Bishkek")
    table = pm.groupby([local.month, local.hour]).mean()
    t = pd.DatetimeIndex(rows["time"]).tz_convert("Asia/Bishkek")
    return table.reindex(pd.MultiIndex.from_arrays([t.month, t.hour])).to_numpy()


def scores(y: pd.Series, p: np.ndarray) -> dict:
    e, bad, warned = p - y, y >= UNHEALTHY, p >= UNHEALTHY
    hit = int((bad & warned).sum())
    return {"mae": float(np.abs(e).mean()), "rmse": float(np.sqrt((e ** 2).mean())),
            "bias": float(e.mean()),
            "unhealthy_recall": hit / max(int(bad.sum()), 1),
            "unhealthy_precision": hit / max(int(warned.sum()), 1)}


def skill_interval(rows, model, baseline, n=1000) -> list[float]:
    """95% interval of the MAE reduction, resampling whole weeks (hours are not independent)."""
    week = (rows["issue"] - rows["issue"].min()).dt.days // 7
    g = pd.DataFrame({"w": week, "m": (rows[model] - rows["y"]).abs(),
                      "b": (rows[baseline] - rows["y"]).abs()}).groupby("w").sum().to_numpy()
    pick = np.random.default_rng(0).integers(0, len(g), (n, len(g)))
    s = g[pick].sum(axis=1)
    return [round(float(v), 3) for v in np.quantile(1 - s[:, 0] / s[:, 1], [0.025, 0.975])]


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    pm = monitor()
    era5, fc = weather_features(load("era5")), weather_features(load("forecast_d2"))
    cams = hourly(load("cams"))["pm2_5"]
    train = make_rows(pm, era5, str(pm.index.min().date()), "2024-01-01")
    train = train[train["time"] < "2024-01-01"]
    val = make_rows(pm, fc, "2024-01-01", "2024-07-01").dropna(subset=["y", "temperature_2m"])
    test = make_rows(pm, fc, "2024-07-01", "2025-04-01").dropna(subset=["y", "temperature_2m"])
    print("rows", len(train), len(val), len(test))

    chosen, choice_log = {}, {}
    for name, cols in FEATURES.items():
        maes = {t: scores(val["y"], fit(train, cols, t)(val))["mae"] for t in ("mean", "log", "mae")}
        chosen[name], choice_log[name] = min(maes, key=lambda t: maes[t]), maes

    # Refit on train + validation period, then score the test period once.
    refit = pd.concat([train, make_rows(pm, era5, "2024-01-01", "2024-06-29")])
    for name, cols in FEATURES.items():
        test[name] = fit(refit, cols, chosen[name])(test)
    test["persistence"] = test["last"]
    test["same_hour_yesterday"] = test["same_hour"].fillna(test["mean_24h"])
    test["climatology"] = climatology(pm[pm.index < "2024-07-01"], test)
    test["cams"] = cams.reindex(pd.DatetimeIndex(test["time"])).to_numpy()
    methods = [*FEATURES, "persistence", "same_hour_yesterday", "climatology", "cams"]
    n_all = len(test)
    test = test.dropna(subset=methods)  # every method is scored on identical hours

    month = pd.DatetimeIndex(test["time"]).tz_convert("Asia/Bishkek").month
    cuts = {"all": np.ones(len(test), bool), "winter_nov_feb": month.isin([11, 12, 1, 2]),
            "lead_1_24": (test["lead"] <= 24).to_numpy(), "lead_25_48": (test["lead"] > 24).to_numpy()}
    out: dict[str, Any] = {"validation_mae": choice_log, "chosen_target": chosen,
           "test_period": [str(test["time"].min()), str(test["time"].max())],
           "test_rows": len(test), "test_rows_dropped": n_all - len(test), "test": {}}
    for cut, mask in cuts.items():
        part = test[mask]
        table = {m: {k: round(v, 3) for k, v in scores(part["y"], part[m]).items()} for m in methods}
        best = min(methods[2:5], key=lambda m: table[m]["mae"])
        out["test"][cut] = {"rows": len(part), "mean_pm25": round(float(part["y"].mean()), 1),
                            "scores": table, "best_simple_baseline": best,
                            "mae_reduction_95ci": {m: skill_interval(part, m, best) for m in FEATURES}}
        print(f"\n{cut}: n={len(part)} mean={part['y'].mean():.1f} best baseline={best}")
        print(pd.DataFrame(table).T.to_string(), out["test"][cut]["mae_reduction_95ci"])
    (RESULTS / "evaluation.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
