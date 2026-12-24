"""Post tomorrow's planned power cuts in Bishkek to the Telegram channel, once for each day.

The list is published by kaktus.media from the power company's notices; the post links to it.
"""
from __future__ import annotations

import html
import re

import pandas as pd
import requests

from .post import TZ, posted, send

HOME = "https://kaktus.media/"
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября",
          "октября", "ноября", "декабря"]
SLUGS = ["ianvaria", "fevralia", "marta", "aprelia", "maia", "iunia", "iulia", "avgysta", "sentiabria",
         "oktiabria", "noiabria", "dekabria"]
LIMIT = 3000  # Telegram allows 4096 characters


def link(page: str, day: pd.Timestamp) -> str | None:
    """Address of the list for `day` on the front page. Slugs carry no year: the front page is recent."""
    pattern = rf"{HOME}doc/\d+_{day.day}_{SLUGS[day.month - 1]}_v_chasti_bishkeka[^\"/]*otkluchat_svet[^\"/]*\.html"
    found = re.findall(pattern, page)
    return max(found, key=lambda url: int(re.findall(r"/doc/(\d+)", url)[0])) if found else None


def cuts(page: str, day: pd.Timestamp) -> dict[str, list[str]]:
    """Hours -> places in the city. Villages around it stay behind the link."""
    title = rf"<h2[^>]*>\s*{day.day} {MONTHS[day.month - 1]}\b.*?</h2>(.*?)(?:<h2|$)"
    section = re.search(title, page, re.DOTALL)
    out: dict[str, list[str]] = {}
    hours = None
    for bold, item in re.findall(r"<b>(.*?)</b>|<li[^>]*>(.*?)</li>", section[1] if section else "", re.DOTALL):
        text = html.unescape(re.sub(r"<[^>]+>", "", bold or item)).strip()
        text = re.sub(r"[\"«»“”]", "", text)
        if bold:
            clock = re.fullmatch(r"(\d\d:\d\d)\s*[-–—]\s*(\d\d:\d\d)", text)
            hours = f"{clock[1]} до {clock[2]}" if clock else None
        elif hours and text and not text.startswith("с. "):
            out.setdefault(hours, []).append(re.sub(r"^ул\. ([^,]+), (?=\d)", r"\1 ", text))
    return dict(sorted(out.items()))


def message(found: dict[str, list[str]], url: str, tomorrow: bool) -> str:
    when = "завтра" if tomorrow else "сегодня"
    lines = [f"Бишкек, {when} опять будут отключать свет! Проверьте свою улицу", ""]
    for hours, places in found.items():
        line = f"{hours} {', '.join(places)}"
        if len("\n".join(lines)) + len(line) > LIMIT:
            lines.append("И еще много улиц, смотрите по ссылке")
            break
        lines.append(line)
    lines += ["", "Зарядите телефон и налейте чай в термос заранее ❤️", "",
              f"Весь список вместе с селами: {url}"]
    return "\n".join(lines)


def target(done: list[str], now: pd.Timestamp) -> pd.Timestamp | None:
    """The day to post about: tomorrow from 17:00, or today until noon if the evening was missed."""
    local = now.tz_convert(TZ)
    if 17 <= local.hour < 23:
        day = local.normalize() + pd.Timedelta(days=1)
    elif 6 <= local.hour < 12:
        day = local.normalize()
    else:
        return None
    return None if f"{day:%Y-%m-%d} power" in done else day


def read(url: str) -> str:
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    r.encoding = "utf-8"
    return r.text


def main() -> None:
    now = pd.Timestamp.now(tz="UTC")
    day = target(posted(), now)
    if day is None:
        print("no power cut post due")
        return
    url = link(read(HOME), day)
    found = cuts(read(url), day) if url else {}
    if not url or not found:
        print("no list of power cuts yet")
        return
    send(message(found, url, day.date() > now.tz_convert(TZ).date()), f"{day:%Y-%m-%d} power")


if __name__ == "__main__":
    main()
