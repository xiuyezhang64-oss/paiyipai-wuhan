"""行程单 → .ics 日历文件：每站一个日程（带地址、理由、导航链接），需要预约的站在前一晚 20:00 提醒。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

CST = timezone(timedelta(hours=8))


def _esc(s: str) -> str:
    return str(s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line: str) -> str:
    """RFC 5545：每行不超过 75 字节，超出按字符边界折行（续行以一个空格开头）。"""
    out, cur, size = [], "", 0
    for ch in line:
        b = len(ch.encode("utf-8"))
        if size + b > 73:
            out.append(cur)
            cur, size = " " + ch, 1 + b
        else:
            cur += ch
            size += b
    out.append(cur)
    return "\r\n".join(out)


def _utc(date_s: str, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    d = datetime.fromisoformat(date_s).replace(tzinfo=CST) + timedelta(hours=h, minutes=m)  # 允许 24:30 这类跨日时间
    return d.astimezone(timezone.utc)


def _stamp(d: datetime) -> str:
    return d.strftime("%Y%m%dT%H%M%SZ")


def _event(uid: str, start: datetime, end: datetime, summary: str, location: str = "", desc: str = "", alarm_min: int | None = None) -> list[str]:
    ev = ["BEGIN:VEVENT", f"UID:{uid}@paiyipai-wuhan", f"DTSTAMP:{_stamp(start)}", f"DTSTART:{_stamp(start)}", f"DTEND:{_stamp(end)}",
          f"SUMMARY:{_esc(summary)}"]
    if location:
        ev.append(f"LOCATION:{_esc(location)}")
    if desc:
        ev.append(f"DESCRIPTION:{_esc(desc)}")
    if alarm_min is not None:
        ev += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_esc(summary)}", f"TRIGGER:-PT{alarm_min}M", "END:VALARM"]
    ev.append("END:VEVENT")
    return ev


def build(result: dict, uid_prefix: str = "trip") -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//paiyipai-wuhan//hanxiaotun//ZH", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             "X-WR-CALNAME:拍一拍武汉 · 行程单", "X-WR-TIMEZONE:Asia/Shanghai"]
    n = 0
    for di, day in enumerate(result.get("days", [])):
        date_s = day["date"]
        for si, s in enumerate(day.get("stops", [])):
            if s.get("meal_before") and day.get("food"):
                f = day["food"][0]
                ms = _utc(date_s, s["meal_before"])
                lines += _event(f"{uid_prefix}-{n}", ms, ms + timedelta(minutes=60), f"🍜 {f['name']}", f["name"],
                                (f.get("summary") or "") + (f"\n导航：{f['nav']}" if f.get("nav") else ""))
                n += 1
            desc = [f"因为：{s.get('reason', '')}"]
            if s.get("ticket"):
                desc.append(f"票价：{s['ticket']}")
            if s.get("hours"):
                desc.append(f"开放：{s['hours']}")
            if s.get("metro"):
                desc.append(f"地铁：{s['metro']}")
            if s.get("transit_next"):
                desc.append(f"下一站：{s['transit_next']}")
            if s.get("nav"):
                desc.append(f"导航：{s['nav']}")
            desc.append("—— 汉小豚 · 拍一拍武汉（门票与开放时间以景区当日公告为准）")
            st, en = _utc(date_s, s["start"]), _utc(date_s, s["end"])
            lines += _event(f"{uid_prefix}-{n}", st, en, f"Day {di + 1} · {s['name']}", s.get("address") or s["name"], "\n".join(desc),
                            alarm_min=60 if si == 0 else 15)
            n += 1
            if s.get("booking"):
                remind = _utc(date_s, "20:00") - timedelta(days=1)
                lines += _event(f"{uid_prefix}-{n}", remind, remind + timedelta(minutes=15), f"记得预约：{s['name']}（明天 {s['start']} 去）",
                                "", f"手册提示：{s['booking'].get('how', '')}", alarm_min=0)
                n += 1
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"
