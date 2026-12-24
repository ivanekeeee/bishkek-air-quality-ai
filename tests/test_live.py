import numpy as np
import pandas as pd
import pytest

from bishkek_air.city import issue_rows, shift
from bishkek_air.live import city_median, recent_gap, self_check

NOW = pd.Timestamp("2026-01-02 12:00", tz="UTC")
HOURS = pd.date_range(end=NOW, periods=24, freq="h")
BASE = pd.Series(50.0, index=HOURS)


def log(times, values):
    return pd.DataFrame([(t.isoformat(), i, v) for t in times for i, v in enumerate(values)],
                        columns=["time", "id", "pm25"])


def test_city_median_needs_several_districts():
    assert city_median(log(HOURS, [30.0, 700.0])).empty
    assert (city_median(log(HOURS, [30.0, 270.0, 700.0])) == 270).all()


def test_too_few_or_old_readings_give_no_shift():
    level = pd.Series(200.0, index=HOURS)
    assert recent_gap(level[-11:], BASE, NOW) is None
    assert recent_gap(level.shift(freq="-2D"), BASE, NOW) is None


def test_carrying_the_whole_gap_reaches_the_measured_level():
    gap = recent_gap(pd.Series(200.0, index=HOURS), BASE, NOW)
    out = shift([50.0, 50.0], gap, [1, 30], {"day1": 1.0, "day2": 0.0})
    assert out == pytest.approx([200.0, 50.0])


def test_self_check_uses_the_latest_forecast_made_before_the_hour():
    t = HOURS[-1]
    f = pd.DataFrame({"issued": [HOURS[0], HOURS[6]], "time": [t, t], "pm25": [10.0, 80.0]})
    f = f.astype({"issued": str, "time": str})
    assert self_check(f, pd.Series(90.0, index=HOURS), NOW) == [{"time": t.isoformat(), "said": 80.0, "seen": 90.0}]


def test_shift_inputs_do_not_see_past_the_issue_time():
    t = pd.date_range("2026-01-01", periods=24 * 6, freq="h", tz="UTC")
    d = pd.DataFrame({"y": np.arange(len(t)) + 1.0, "base": 50.0}, index=t)
    cut = pd.Timestamp("2026-01-03", tz="UTC")
    changed = d.copy()
    changed.loc[changed.index > cut, "y"] = 900.0
    cols = ["lead", "gap", "mean_last_24h", "same_hour"]
    a, b = (r.loc[r["issue"] == cut, cols] for r in map(issue_rows, (d, changed)))
    assert len(a) == 48
    pd.testing.assert_frame_equal(a, b)


def test_weather_copy_is_used_for_twelve_hours_only(tmp_path, monkeypatch):
    import pytest

    from bishkek_air import live

    copy, start = tmp_path / "weather.csv", pd.Timestamp("2026-12-25T00:00Z")
    fresh = pd.DataFrame({"time": pd.date_range(start, periods=3, freq="h"), "wind_speed_10m": [1.0, 2.0, 3.0]})
    monkeypatch.setattr(live, "current_weather", lambda: fresh)
    live.weather_or_copy(start, copy)

    def down():
        raise RuntimeError("gave up")

    monkeypatch.setattr(live, "current_weather", down)
    raw, fetched = live.weather_or_copy(start + pd.Timedelta(hours=11), copy)
    pd.testing.assert_frame_equal(raw, fresh, check_dtype=False)
    assert fetched == start
    with pytest.raises(RuntimeError):
        live.weather_or_copy(start + pd.Timedelta(hours=13), copy)
