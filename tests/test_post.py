import pandas as pd

from bishkek_air.post import due, summary

NOW = pd.Timestamp("2026-12-25 02:10", tz="UTC")  # 08:10 in Bishkek


def forecast(shifted=True, snow=0.0):
    times = pd.date_range("2026-12-25 03:00", periods=48, freq="h", tz="UTC")
    pm = [100.0] * 48
    pm[4] = pm[5] = 40.0  # 13:00 and 14:00 in Bishkek
    pm[30] = pm[31] = 1.0  # tomorrow must not be offered as today
    return {"shifted": shifted, "hours": [{"time": t.isoformat(), "pm25": v, "feels": -12, "snow": snow}
                                          for t, v in zip(times, pm)]}


def test_summary_offers_todays_cleanest_two_hours():
    text = summary(forecast(), NOW)
    assert "на 25.12" in text
    assert "с 13:00 до 15:00, около 40" in text
    assert "до −12 °C" in text
    assert "снег" not in text and "занижать" not in text


def test_summary_warns_about_snow_and_an_unadjusted_forecast():
    text = summary(forecast(shifted=False, snow=0.2), NOW)
    assert "снег" in text and "занижать" in text


def test_post_is_sent_once_in_the_morning_with_a_fresh_forecast():
    hour = pd.Timedelta(hours=1)
    assert due([], NOW - hour, NOW)
    assert not due(["2026-12-25"], NOW - hour, NOW)
    assert not due([], NOW - 4 * hour, NOW)
    assert not due([], NOW, NOW + 6 * hour)
