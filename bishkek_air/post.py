"""Send one morning summary a day to a Telegram channel.

Does nothing unless TELEGRAM_TOKEN (a repository secret) and TELEGRAM_CHAT are set.
"""
from __future__ import annotations

import json
import os

import pandas as pd
import requests

from .live import ROOT, append

PAGE = "https://ivanekeeee.github.io/bishkek-air-quality-ai/"
LEVELS = [(9, "хорошо"), (35.4, "умеренно"), (55.4, "вредно для чувствительных групп"),
          (125.4, "вредно"), (225.4, "очень вредно")]
TZ = "Asia/Bishkek"


def level(v: float) -> str:
    return next((name for top, name in LEVELS if v <= top), "опасно")


def summary(forecast: dict, now: pd.Timestamp) -> str:
    """Today's hours from now to 22:00, in the reader's own terms."""
    h = pd.DataFrame(forecast["hours"])
    h["time"] = pd.to_datetime(h["time"], utc=True).dt.tz_convert(TZ)
    today = h[(h["time"] >= now) & (h["time"].dt.date == now.tz_convert(TZ).date()) & (h["time"].dt.hour < 22)]
    today = today.reset_index(drop=True)
    if len(today) < 4:
        raise ValueError("not enough hours left today")
    pairs = today["pm25"].rolling(2).mean()
    i = int(pairs.idxmin())
    start, mean = today["time"][i - 1], today["pm25"].mean()
    lines = [f"Сегодня выходить? Воздух Бишкека на {start:%d.%m}",
             f"Днём в среднем около {mean:.0f} мкг/м³ PM2.5: {level(mean)}.",
             f"Чище всего с {start:%H:%M} до {start + pd.Timedelta(hours=2):%H:%M}, около {pairs[i]:.0f}.",
             f"Мороз: ощущается до {today['feels'].min():.0f} °C.".replace("-", "−")
             if today["feels"].min() < 0 else ""]
    if today["snow"].sum() > 0:
        lines.append("Ждём снег, может быть скользко.")
    if not forecast["shifted"]:
        lines.append("Прогноз ещё не подстроен под датчики и может сильно занижать смог.")
    lines += [f"Воздух по районам и прогноз без интернета: {PAGE}", "Прогноз экспериментальный."]
    return "\n".join(x for x in lines if x)


def due(posted: list[str], issued: pd.Timestamp, now: pd.Timestamp) -> bool:
    """Once a day, between 7:00 and 12:00, and only with a fresh forecast."""
    local = now.tz_convert(TZ)
    return (7 <= local.hour < 12 and f"{local:%Y-%m-%d}" not in posted
            and now - issued < pd.Timedelta(hours=3))


def main() -> None:
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT")
    if not token or not chat:
        print("Telegram is not set up; nothing sent")
        return
    now = pd.Timestamp.now(tz="UTC")
    forecast = json.loads((ROOT / "site" / "forecast.json").read_text(encoding="utf-8"))
    path = ROOT / "log" / "posts.csv"
    posted = pd.read_csv(path)["day"].tolist() if path.exists() else []
    if not due(posted, pd.Timestamp(forecast["issued"]), now):
        print("no post due")
        return
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=30,
                      json={"chat_id": chat, "text": summary(forecast, now)})
    if not r.ok:  # the URL holds the token, so never print the exception or the URL
        raise SystemExit(f"Telegram refused the post: {r.status_code}")
    append(path, ["day"], [[f"{now.tz_convert(TZ):%Y-%m-%d}"]])
    print("posted")


if __name__ == "__main__":
    main()
