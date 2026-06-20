"""ISO week parsing and date window helpers."""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta, timezone

ISO_WEEK_PATTERN = re.compile(r"^(\d{4})-W(\d{2})$")


def parse_iso_week(iso_week: str) -> tuple[int, int]:
    """Parse ``2026-W24`` into (year, week)."""
    match = ISO_WEEK_PATTERN.match(iso_week.strip())
    if not match:
        raise ValueError(f"Invalid ISO week format: {iso_week!r} (expected YYYY-Www)")

    year, week = int(match.group(1)), int(match.group(2))
    if week < 1 or week > 53:
        raise ValueError(f"Invalid ISO week number: {week}")

    # Validate week exists for year
    datetime.fromisocalendar(year, week, 1)
    return year, week


def iso_week_bounds(iso_week: str) -> tuple[datetime, datetime]:
    """Return UTC bounds (Monday 00:00, Sunday 23:59:59.999999) for an ISO week."""
    year, week = parse_iso_week(iso_week)
    monday = datetime.fromisocalendar(year, week, 1).replace(tzinfo=timezone.utc)
    sunday_end = datetime.fromisocalendar(year, week, 7).replace(tzinfo=timezone.utc) + timedelta(
        hours=23, minutes=59, seconds=59, microseconds=999999
    )
    return monday, sunday_end


def rolling_window_bounds(iso_week: str, window_weeks: int) -> tuple[datetime, datetime]:
    """Rolling review window ending at the ISO week's Sunday."""
    _, window_end = iso_week_bounds(iso_week)
    start_date = window_end.date() - timedelta(weeks=window_weeks)
    window_start = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
    return window_start, window_end


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def current_iso_week() -> str:
    """Current UTC date as ISO week label (e.g. 2026-W24)."""
    today = datetime.now(timezone.utc).date()
    year, week, _ = today.isocalendar()
    return f"{year}-W{week:02d}"


_MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)


def format_section_heading(iso_week: str) -> str:
    """Stable Doc anchor, e.g. ``2026-W24 — 9 Jun to 15 Jun 2026``."""
    monday, sunday = iso_week_bounds(iso_week)
    start = f"{monday.day} {_MONTHS[monday.month - 1]}"
    end = f"{sunday.day} {_MONTHS[sunday.month - 1]} {sunday.year}"
    return f"{iso_week} — {start} to {end}"


def iter_iso_weeks(from_week: str, to_week: str) -> list[str]:
    """Inclusive range of ISO week labels from ``from_week`` through ``to_week``."""
    start_year, start_week = parse_iso_week(from_week)
    end_year, end_week = parse_iso_week(to_week)
    start_monday = datetime.fromisocalendar(start_year, start_week, 1)
    end_monday = datetime.fromisocalendar(end_year, end_week, 1)
    if start_monday > end_monday:
        raise ValueError(
            f"Invalid week range: {from_week!r} is after {to_week!r}"
        )

    weeks: list[str] = []
    current = start_monday
    while current <= end_monday:
        year, week, _ = current.isocalendar()
        weeks.append(f"{year}-W{week:02d}")
        current += timedelta(weeks=1)
    return weeks
