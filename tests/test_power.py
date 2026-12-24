import pandas as pd

from bishkek_air.power import cuts, link, message, target

DAY = pd.Timestamp("2026-12-25", tz="Asia/Bishkek")
PAGE = """<h2>Другое</h2><b>01:00-02:00</b><ul><li>ул. Чужая, 1</li></ul>
<h2>25 декабря, пятница</h2><p><u><em>Восточный РЭС:</em></u></p>
<p><b>09:30-17:00</b><p><ul class="bb-list"><li>ул. Бакинская, 28</li></ul>
<p><b>09:00-17:00</b><p><ul class="bb-list"><li>с. Достук, ул. 4-я линия</li><li>ул. Нарвская, 70</li></ul>
<p><b>09:30-17:00</b><p><ul><li>жилмассив "Кок-Жар"</li></ul>
<h2> Контакты </h2><b>10:00-11:00</b><ul><li>ул. Не та, 5</li></ul>"""


def test_reads_only_that_day_and_leaves_villages_out():
    assert cuts(PAGE, DAY) == {"09:00 до 17:00": ["Нарвская 70"],
                               "09:30 до 17:00": ["Бакинская 28", "жилмассив Кок-Жар"]}


def test_another_day_or_layout_gives_nothing():
    assert cuts(PAGE, DAY + pd.Timedelta(days=1)) == {}
    assert cuts("<p>changed</p>", DAY) == {}


def test_finds_the_newest_list_for_the_day():
    a = "https://kaktus.media/doc/%d_%s_dekabria_v_chasti_bishkeka_otkluchat_svet_spisok_ylic.html"
    page = " ".join(f'<a href="{a % (n, d)}">' for n, d in [(90, "24"), (100, "25"), (99, "25")])
    assert link(page, DAY) == a % (100, "25")
    assert link(page, DAY + pd.Timedelta(days=5)) is None


def test_message_is_short_and_links_the_source():
    text = message({f"{i:02d}:00 до 17:00": ["улица " * 50] for i in range(24)}, "https://example.org", True)
    assert len(text) < 4096 and "завтра" in text and "https://example.org" in text and "еще много улиц" in text


def test_posts_tomorrow_in_the_evening_and_catches_up_in_the_morning():
    evening, morning = pd.Timestamp("2026-12-24 12:00", tz="UTC"), pd.Timestamp("2026-12-25 02:00", tz="UTC")
    assert target([], evening) == target([], morning) == DAY
    assert target(["2026-12-25 power"], morning) is None
    assert target([], pd.Timestamp("2026-12-24 20:00", tz="UTC")) is None
