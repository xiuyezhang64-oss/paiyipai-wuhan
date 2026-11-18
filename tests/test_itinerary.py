import asyncio
from datetime import date

from receptionist import itinerary
from receptionist.kb import get_kb

MON = date(2026, 11, 23)


def test_closed_on_monday_for_provincial_museum():
    a = next(x for x in get_kb().attractions if x["name"] == "湖北省博物馆")
    assert itinerary.closed_on(a, MON) is True and itinerary.closed_on(a, date(2026, 11, 24)) is False


def test_schedule_day_assigns_times():
    stops = [{"name": "黄鹤楼公园", "duration_hours": 2}, {"name": "昙华林历史文化街区", "duration_hours": 2}]
    out = itinerary.schedule_day(stops, date(2026, 11, 21), "normal")
    assert out[0]["start"] == "09:00" and out[0]["end"] == "11:00" and out[1]["start"] >= "11:00"


def test_cost_account_counts_tickets_per_person():
    stops = [{"ticket": "70元/人（学生票、60岁以上老人票半价）"}, {"ticket": "免费，需预约"}]
    acc = itinerary.cost_account(stops, people=2)
    assert acc["tickets"] == 140 and "–" in acc["meal_range"]


def _fake_extract(text, today):
    return {"days": 2, "party": "亲子", "interests": ["亲子"], "must": ["黄鹤楼公园"], "pace": "relaxed", "people": 3}


def _fake_write(payload):
    return "总述。"


def test_build_avoids_monday_museum_and_keeps_must(monkeypatch):
    async def fake_forecast(start, days):
        return [{"date": "2026-11-23", "max": 15, "min": 7, "code": "多云", "rain_prob": 10, "source": "forecast"}] * days
    monkeypatch.setattr(itinerary.weather, "forecast", fake_forecast)
    r = asyncio.run(itinerary.build("周一开始玩两天带孩子，想去黄鹤楼", today=date(2026, 11, 17),
                                    llm_extract=_fake_extract, llm_write=_fake_write, start_override=MON))
    names = [s["name"] for d in r["days"] for s in d["stops"]]
    assert "黄鹤楼公园" in names
    day1 = r["days"][0]
    assert day1["weekday"] == "周一" and "湖北省博物馆" not in [s["name"] for s in day1["stops"]]
    assert all(s["reason"] for d in r["days"] for s in d["stops"])
    assert day1["time_account"]["total"] <= day1["time_account"]["budget"] + itinerary.OVERRUN_TOLERANCE + 0.01
    assert r["summary"] == "总述。" and r["params"]["people"] == 3
    assert len(names) == len(set(names))


def test_choice_meal_first_reorders_without_llm(monkeypatch):
    async def fake_forecast(start, days):
        return [{"date": "2026-11-21", "max": 18, "min": 9, "code": "多云", "rain_prob": 10, "source": "forecast"}] * days
    monkeypatch.setattr(itinerary.weather, "forecast", fake_forecast)
    params = {"start": "2026-11-21", "days": 1, "party": "", "interests": ["历史", "美食"], "must": ["黄鹤楼公园"], "pace": "normal", "people": 2}
    base = asyncio.run(itinerary.build("x", today=date(2026, 11, 17), params_override=params))
    assert base["decision"] and base["decision"]["key"] == "hbx" and base["params"]["people"] == 2
    chosen = asyncio.run(itinerary.build("x", today=date(2026, 11, 17), params_override=params, choices={"hbx": "怕饿"}))
    day = chosen["days"][0]
    assert day["stops"][0].get("meal_before") and day["food"][0]["before"] == day["stops"][0]["name"]
    assert chosen["decision"] is None and chosen["decided"][0]["chosen"] == "怕饿"
    assert "过早" in day["stops"][0]["reason"]


def test_backfill_fills_time_after_trim(monkeypatch):
    async def fake_forecast(start, days):
        return [{"date": "2026-11-28", "max": 15, "min": 7, "code": "多云", "rain_prob": 10, "source": "forecast"}] * days
    monkeypatch.setattr(itinerary.weather, "forecast", fake_forecast)
    r = asyncio.run(itinerary.build("下周末两天带孩子，想去黄鹤楼", date(2026, 11, 18),
                                    params_override={"must": ["黄鹤楼公园"], "party": "亲子", "pace": "relaxed", "days": 2}))
    d1 = r["days"][0]
    ta = d1["time_account"]
    assert ta["total"] <= ta["budget"] + itinerary.OVERRUN_TOLERANCE
    assert len(d1["stops"]) >= 2, "砍站后应补近站，不能一天只剩一站"
    assert all(s.get("nav", "").startswith("https://uri.amap.com/") for s in d1["stops"])
    assert "route_km" in ta


def test_named_places_in_text_are_always_included_even_if_llm_misses_them(monkeypatch):
    async def fake_forecast(start, days):
        return [{"date": "2026-11-28", "max": 15, "min": 7, "code": "多云", "rain_prob": 10, "source": "forecast"}] * days
    monkeypatch.setattr(itinerary.weather, "forecast", fake_forecast)
    assert itinerary.named_in_text("想去黄鹤楼和省博，再逛逛户部巷") == ["黄鹤楼公园", "湖北省博物馆", "户部巷美食街"]
    assert itinerary.named_in_text("随便逛逛") == []

    def forgetful_extract(text, today):          # 模型漏掉了省博
        return {"days": 2, "party": "亲子", "must": ["黄鹤楼公园"], "pace": "relaxed"}
    r = asyncio.run(itinerary.build("下周末两天带孩子，想去黄鹤楼和省博", date(2026, 11, 18), llm_extract=forgetful_extract))
    names = [s["name"] for d in r["days"] for s in d["stops"]]
    assert "黄鹤楼公园" in names and "湖北省博物馆" in names
    assert r["params"]["must"][:2] == ["黄鹤楼公园", "湖北省博物馆"]
