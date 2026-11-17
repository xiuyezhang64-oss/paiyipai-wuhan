from datetime import date

from receptionist import dates

T = date(2026, 11, 17)  # 周二


def test_tomorrow():
    assert dates.resolve("明天去一天", T) == (date(2026, 11, 18), 1)


def test_this_weekend_and_next_weekend():
    assert dates.resolve("这周末两天", T) == (date(2026, 11, 21), 2)
    assert dates.resolve("下周末玩两天", T) == (date(2026, 11, 28), 2)


def test_national_day():
    assert dates.resolve("国庆去三天", T) == (date(2027, 10, 1), 3)


def test_mid_month():
    s, n = dates.resolve("12月中旬玩 3 天", T)
    assert s == date(2026, 12, 15) and n == 3


def test_explicit_date():
    assert dates.resolve("11月25日到27日", T) == (date(2026, 11, 25), 3)


def test_unknown():
    assert dates.resolve("带孩子玩", T) == (None, None)
