"""Send a morning and an evening summary each day to a Telegram channel.

Does nothing unless TELEGRAM_TOKEN (a repository secret) and TELEGRAM_CHAT are set.
"""
from __future__ import annotations

import json
import os

import pandas as pd
import requests

from .live import ROOT, append

PAGE = "https://ivanekeeee.github.io/bishkek-air-quality-ai/?ref=telegram"
TZ = "Asia/Bishkek"
LOG = ROOT / "log" / "posts.csv"
# Plain words instead of readings: the first readers told us the numbers mean nothing to them.
AIR = [(35.4, "дышать можно! Выходите гулять, пока есть такой воздух ❤️"),
       (55.4, "воздух так себе. С детьми лучше гулять недолго"),
       (125.4, "смог чувствуется. Без дела на улице лучше не задерживаться"),
       (225.4, "смог сильный! Детей и пожилых поберегите, пусть побудут дома"),
       (float("inf"), "дышать просто нечем! Если можете остаться дома, останьтесь ❤️")]
ASK = ["Как у вас сегодня за окном?", "Горы сегодня видно?", "Чем пахнет в вашем районе?",
       "Вы сегодня выходите или дома?", "Кому переслать, чтобы оделся теплее?"]


def words(v: float) -> str:
    return next(text for top, text in AIR if v <= top)


def summary(forecast: dict, now: pd.Timestamp, slot: str = "morning") -> str:
    """Morning: today from now to 22:00. Evening: tomorrow from 7:00 to 22:00."""
    h = pd.DataFrame(forecast["hours"])
    h["time"] = pd.to_datetime(h["time"], utc=True).dt.tz_convert(TZ)
    local = now.tz_convert(TZ)
    day = (local + pd.Timedelta(days=int(slot == "evening"))).date()
    hours = h[(h["time"] >= now) & (h["time"].dt.date == day) & h["time"].dt.hour.between(7, 21)]
    hours = hours.reset_index(drop=True)
    if len(hours) < 4:
        raise ValueError("not enough hours left")
    pairs = hours["pm25"].rolling(2).mean()
    i = int(pairs.idxmin())
    start, mean, cold = hours["time"][i - 1], hours["pm25"].mean(), hours["feels"].min()
    lines = [("Доброе утро, Бишкек! Сегодня " if slot == "morning" else "Бишкек, что обещают на завтра: ") + words(mean)]
    if mean > 35.4 and pairs[i] < 0.85 * mean:
        lines.append(f"Если надо выйти, легче всего будет с {start:%H:%M} до {start + pd.Timedelta(hours=2):%H:%M}")
    elif mean > 35.4:
        lines.append("Хорошего часа для прогулки, похоже, не будет(")
    if cold <= -10:
        lines.append(f"И мороз! По ощущениям до −{abs(cold):.0f}, одевайтесь теплее")
    if hours["snow"].sum() > 0:
        lines.append("Обещают снег, осторожнее на дорогах!")
    if not forecast["shifted"]:
        lines.append("Это прогноз, на деле смог может быть и сильнее")
    else:
        lines.append("Это прогноз, он может ошибаться")
    lines += [f"Что прямо сейчас в вашем районе: {PAGE}", ASK[local.dayofyear % len(ASK)]]
    return "\n\n".join(lines)


def due(posted: list[str], issued: pd.Timestamp, now: pd.Timestamp) -> str | None:
    """Which post to send now, if any: each one once a day and only with a fresh forecast."""
    local = now.tz_convert(TZ)
    slot = "morning" if 7 <= local.hour < 12 else "evening" if 19 <= local.hour < 23 else None
    fresh = now - issued < pd.Timedelta(hours=3)
    return slot if slot and fresh and f"{local:%Y-%m-%d} {slot}" not in posted else None


def posted() -> list[str]:
    return pd.read_csv(LOG)["post"].tolist() if LOG.exists() else []


def send(text: str, name: str) -> None:
    """Send to the channel and remember the post by name, so that it is not sent twice."""
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT")
    if not token or not chat:
        print("Telegram is not set up; nothing sent")
        return
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=30,
                      json={"chat_id": chat, "text": text})
    if not r.ok:  # the URL holds the token, so never print the exception or the URL
        raise SystemExit(f"Telegram refused the post: {r.status_code}")
    append(LOG, ["post"], [[name]])
    print("posted", name)


def main() -> None:
    now = pd.Timestamp.now(tz="UTC")
    forecast = json.loads((ROOT / "site" / "forecast.json").read_text(encoding="utf-8"))
    slot = due(posted(), pd.Timestamp(forecast["issued"]), now)
    if slot is None:
        print("no post due")
        return
    send(summary(forecast, now, slot), f"{now.tz_convert(TZ):%Y-%m-%d} {slot}")


if __name__ == "__main__":
    main()
