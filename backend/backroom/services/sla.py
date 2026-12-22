"""Business-hours arithmetic for SLA clocks.

A calendar is a time zone, working intervals per weekday and a set of holidays. A clock with no
calendar runs around the clock (24x7).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DEFAULT_HOURS = {d: ([["08:00", "17:00"]] if d not in ("sat", "sun") else []) for d in DAYS}


@dataclass
class Calendar:
    tz: str
    hours: dict[str, list[list[str]]]
    holidays: set[date] = field(default_factory=set)

    def intervals(self, day: date) -> list[tuple[datetime, datetime]]:
        if day in self.holidays:
            return []
        zone = ZoneInfo(self.tz)
        out = []
        for start, end in self.hours.get(DAYS[day.weekday()], []):
            s = datetime.combine(day, time.fromisoformat(start), zone)
            e = datetime.combine(day, time.fromisoformat(end), zone)
            if e > s:
                out.append((s.astimezone(UTC), e.astimezone(UTC)))
        return out

    def has_hours(self) -> bool:
        return any(self.hours.get(d) for d in DAYS)


def validate_hours(hours: dict) -> str | None:
    for d, spans in hours.items():
        if d not in DAYS:
            return f"Unknown day {d!r}"
        prev_end = None
        for span in spans:
            if not isinstance(span, list | tuple) or len(span) != 2:
                return f"{d}: each span is [start, end]"
            try:
                s, e = time.fromisoformat(span[0]), time.fromisoformat(span[1])
            except (TypeError, ValueError):
                return f"{d}: times look like 08:30"
            if e <= s:
                return f"{d}: {span[0]} to {span[1]} ends before it starts"
            if prev_end and s < prev_end:
                return f"{d}: spans overlap"
            prev_end = e
    return None


def add_minutes(start: datetime, minutes: int, cal: Calendar | None) -> datetime:
    """The moment `minutes` of working time after `start`."""
    if cal is None or not cal.has_hours():
        return start + timedelta(minutes=minutes)
    remaining = timedelta(minutes=minutes)
    zone = ZoneInfo(cal.tz)
    day = start.astimezone(zone).date() - timedelta(days=1)
    for _ in range(3700):  # ten years of days is a hard stop
        for s, e in cal.intervals(day):
            if e <= start:
                continue
            s = max(s, start)
            span = e - s
            if remaining <= span:
                return s + remaining
            remaining -= span
        day += timedelta(days=1)
    raise ValueError("The calendar has no working time in the next ten years")


def minutes_between(a: datetime, b: datetime, cal: Calendar | None) -> int:
    """Working minutes between two moments (0 if b is before a)."""
    if b <= a:
        return 0
    if cal is None or not cal.has_hours():
        return int((b - a).total_seconds() // 60)
    zone = ZoneInfo(cal.tz)
    day = a.astimezone(zone).date() - timedelta(days=1)
    last = b.astimezone(zone).date() + timedelta(days=1)
    total = timedelta()
    while day <= last:
        for s, e in cal.intervals(day):
            lo, hi = max(s, a), min(e, b)
            if hi > lo:
                total += hi - lo
        day += timedelta(days=1)
    return int(total.total_seconds() // 60)
