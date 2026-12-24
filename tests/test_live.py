import numpy as np
import pandas as pd
import pytest

from bishkek_air.city import issue_rows, shift
from bishkek_air.live import recent_gap

NOW = pd.Timestamp("2026-01-02 12:00", tz="UTC")
HOURS = pd.date_range(end=NOW, periods=24, freq="h")
BASE = pd.Series(50.0, index=HOURS)


def readings(times, value):
    return pd.DataFrame({"time": [t.isoformat() for t in times], "pm25_raw": value})


def test_too_few_or_old_readings_give_no_shift():
    assert recent_gap(readings(HOURS[-11:], 200.0), BASE, NOW) is None
    assert recent_gap(readings(HOURS - pd.Timedelta(days=2), 200.0), BASE, NOW) is None


def test_carrying_the_whole_gap_reaches_the_measured_level():
    gap = recent_gap(readings(HOURS, 200.0), BASE, NOW)
    out = shift([50.0, 50.0], gap, [1, 30], {"day1": 1.0, "day2": 0.0})
    assert out == pytest.approx([200.0, 50.0])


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
