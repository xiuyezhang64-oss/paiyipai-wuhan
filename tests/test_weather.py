import asyncio
from datetime import date

from receptionist import weather


def test_climate_fallback_when_far_future(monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("no net")
    monkeypatch.setattr(weather, "_open_meteo", boom)
    out = asyncio.run(weather.forecast(date(2027, 4, 1), 2))
    assert len(out) == 2 and out[0]["source"] == "climate" and out[0]["max"] == weather.CLIMATE[4]["max"]


def test_label():
    assert weather.label(0) == "晴" and weather.label(61) == "小雨"
