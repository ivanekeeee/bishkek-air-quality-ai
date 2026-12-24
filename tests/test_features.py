import numpy as np
import pandas as pd

from bishkek_air.features import LAGS, clean_pm, make_rows, merge_feeds, weather_features
from bishkek_air.fetch import WEATHER

T = pd.date_range("2024-01-01", periods=24 * 12, freq="h", tz="UTC")


def weather():
    return weather_features(pd.DataFrame({"time": T, **{v: np.arange(len(T)) * 1.0 for v in WEATHER}}))


def test_changing_the_future_does_not_change_the_inputs():
    pm = pd.Series(np.arange(len(T)) * 1.0, index=T)
    cut = pd.Timestamp("2024-01-05", tz="UTC")
    changed = pm.copy()
    changed[changed.index > cut] = 900.0
    a = make_rows(pm, weather(), "2024-01-05", "2024-01-05 01:00")
    b = make_rows(changed, weather(), "2024-01-05", "2024-01-05 01:00")
    assert len(a) == 48
    pd.testing.assert_frame_equal(a[LAGS], b[LAGS])
    assert (b["y"] == 900).all()


def test_target_is_the_value_at_the_lead_time():
    pm = pd.Series(np.arange(len(T)) * 1.0, index=T)
    r = make_rows(pm, weather(), "2024-01-05", "2024-01-05 01:00")
    assert r["last"].iloc[0] == 96
    assert r["y"].tolist() == list(range(97, 145))


def test_values_that_are_not_measurements_become_missing():
    raw = pd.DataFrame({"time": T[:6], "pm25": [-999, 10, 5000, 985, 0.7, -2]})
    s = clean_pm(raw)
    assert s.isna().tolist() == [True, False, True, False, True, False]
    assert s.iloc[5] == 0


def test_second_feed_is_realigned_before_filling_gaps():
    truth = pd.Series(np.random.default_rng(0).integers(0, 300, len(T)) * 1.0, index=T)
    main = truth.copy()
    main.iloc[100:110] = np.nan
    late = truth.copy()
    late.index = late.index + pd.Timedelta(hours=1)
    pd.testing.assert_series_equal(merge_feeds(main, late), truth, check_names=False, check_freq=False)


def test_a_feed_that_disagrees_is_not_used():
    main = pd.Series(10.0, index=T)
    main.iloc[5] = np.nan
    assert merge_feeds(main, pd.Series(99.0, index=T)).isna().sum() == 1


def test_north_wind_blows_south():
    df = pd.DataFrame({"time": T, **{v: 0.0 for v in WEATHER}})
    df["wind_speed_10m"], df["wind_direction_10m"] = 10.0, 0.0
    w = weather_features(df)
    assert np.allclose(w["wind_v"], -10) and np.allclose(w["wind_u"], 0)
