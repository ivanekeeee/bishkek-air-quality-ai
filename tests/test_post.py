import pandas as pd
import pytest

from bishkek_air.post import due, summary

NOW = pd.Timestamp("2026-12-25 02:10", tz="UTC")  # 08:10 in Bishkek
HOUR = pd.Timedelta(hours=1)


def forecast(shifted=True, snow=0.0, level=100.0):
    times = pd.date_range("2026-12-25 03:00", periods=48, freq="h", tz="UTC")
    pm = [level] * 48
    pm[4] = pm[5] = level * 0.4  # 13:00 and 14:00 in Bishkek
    pm[30] = pm[31] = level * 0.01  # 15:00 and 16:00 tomorrow
    return {"shifted": shifted, "hours": [{"time": t.isoformat(), "pm25": v, "feels": -12, "snow": snow}
                                          for t, v in zip(times, pm)]}


def test_each_post_offers_the_cleanest_two_hours_of_its_own_day():
    morning, evening = summary(forecast(), NOW), summary(forecast(), NOW + 12 * HOUR, "evening")
    assert "с 13:00 до 15:00" in morning
    assert "с 15:00 до 17:00" in evening and "завтра" in evening
    assert "до −12" in morning
    assert "снег" not in morning


def test_posts_use_words_not_readings():
    text = summary(forecast(), NOW)
    assert "мкг" not in text and "PM2.5" not in text


@pytest.mark.parametrize(("level", "said"), [(20, "дышать можно"), (100, "смог чувствуется"),
                                             (400, "дышать просто нечем")])
def test_words_follow_the_forecast(level, said):
    assert said in summary(forecast(level=level), NOW)


def test_summary_warns_about_snow_and_an_unadjusted_forecast():
    text = summary(forecast(shifted=False, snow=0.2), NOW)
    assert "снег" in text and "может быть и сильнее" in text


def test_each_post_is_sent_once_with_a_fresh_forecast():
    assert due([], NOW - HOUR, NOW) == "morning"
    assert due(["2026-12-25 morning"], NOW - HOUR, NOW) is None
    assert due(["2026-12-25 morning"], NOW + 11 * HOUR, NOW + 12 * HOUR) == "evening"
    assert due([], NOW - 4 * HOUR, NOW) is None
    assert due([], NOW + 6 * HOUR, NOW + 6 * HOUR) is None
