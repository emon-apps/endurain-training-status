"""Write the sessions left to run this week as an iCalendar file (RFC 5545), one all-day event per session."""

import hashlib
import math
import uuid
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal, NamedTuple

import modules.training_status.planned_run_utils as ts_planned_run_utils
import modules.training_status.planned_strength_utils as ts_planned_strength_utils
from modules.training_status import suggest

PRODID = "-//Endurain//Training status//EN"
# RFC 5545 counts the 75 in octets, and a continuation line spends one of them on its leading space.
_LINE_OCTETS = 75

EntryKind = Literal["run", "strength_a", "strength_b"]


class CalendarEntry(NamedTuple):
    """One session of the week as the calendar holds it: its day, what it is, its title and its figures."""

    day: date
    kind: EntryKind
    summary: str
    description: str


def _js_round(value: float) -> int:
    # The app rounds with `Math.round`, half up; Python's `round` would send 212.5 s/km to 3:32 instead of 3:33.
    return math.floor(value + 0.5)


def _pace(seconds_per_km: float) -> str:
    total = _js_round(seconds_per_km)
    return f"{total // 60}:{total % 60:02d}"


def _paces(slow: float | None, fast: float | None) -> str | None:
    if slow is None or fast is None:
        return None
    if slow == fast:
        return f"{_pace(slow)} /km"
    return f"{_pace(slow)}\u2013{_pace(fast)} /km"


def _session_pace(session: dict[str, Any]) -> str | None:
    """The pace the app writes under a session: none on a hill, the slow end alone at threshold."""
    kind = session["type"]
    if kind == "threshold":
        return _paces(session["pace_slow"], session["pace_slow"])
    if kind in ("vo2max", "steady", "surges") or kind.startswith("pace_"):
        return _paces(session["pace_slow"], session["pace_fast"])
    return None


def _km(value: float) -> str:
    # One decimal under 10 km, none above, as the app rounds them. A point in every language: the server formats
    # no number by locale.
    digits = 1 if 0 < value < 10 else 0
    return f"{value:.{digits}f} km"


def _carries_endurance(day: dict[str, Any]) -> bool:
    if day["kind"] == "easy":
        return True
    return day["kind"] == "long" and not any(r["code"] == "long_hills" for r in day.get("reasons") or [])


def _run_figures(day: dict[str, Any], paces: dict[str, Any]) -> str:
    session = day["session"]
    distance: float | None = day.get("distance_km") if day["kind"] == "long" else None
    lines = [_km(distance) if distance else ts_planned_run_utils.duration(day["minutes"] * 60)]
    if session:
        reps = f"{session['reps']} × {ts_planned_run_utils.duration(session['rep_seconds'])}"
        recovery = session["recovery_seconds"]
        if session["reps"] > 1 and recovery:
            reps += f" / {ts_planned_run_utils.duration(recovery)}"
        lines.append(reps)
        pace = _session_pace(session)
    elif _carries_endurance(day):
        pace = _paces(paces.get("endurance_slow"), paces.get("endurance_fast"))
    else:
        pace = None
    if pace:
        lines.append(pace)
    return "\n".join(lines)


def week_entries(suggestion: dict[str, Any], language: str | None) -> list[CalendarEntry]:
    """Return the runs, then the strength sessions, left to do from the suggestion's day to Sunday.

    A day already run, a rest, pause or race day and an optional day hold no run; a strength session done holds
    nothing. Each entry is named as the session sent to a watch is, and written in figures alone.

    Args:
        suggestion: The ``suggestion`` part of the training status.
        language: The athlete's language.

    Returns:
        The entries, in the order of the days, runs first.
    """
    today = date.fromisoformat(str(suggestion["day"]))
    entries: list[CalendarEntry] = []
    for planned in suggestion["days"]:
        day = date.fromisoformat(str(planned["day"]))
        # `planned_run` keeps an optional day, which rest would do as well: a calendar would make it a duty.
        if planned.get("optional") or not suggest.today_to_sunday(day, today):
            continue
        run = ts_planned_run_utils.planned_run(suggestion, day, language)
        if run is not None:
            entries.append(CalendarEntry(day, "run", run.name, _run_figures(planned, suggestion["paces"])))
    for session in suggestion["strength"]["sessions"]:
        day = date.fromisoformat(str(session["day"]))
        if session["is_done"] or not suggest.today_to_sunday(day, today):
            continue
        slot = session["slot"]
        kind: EntryKind = "strength_a" if slot == "a" else "strength_b"
        name = ts_planned_strength_utils.title(slot, language)
        entries.append(CalendarEntry(day, kind, name, ts_planned_run_utils.duration(session["minutes"] * 60)))
    return entries


def uid(user_id: uuid.UUID, day: date, kind: EntryKind) -> str:
    """The event's id: the same for a session from one download to the next, and no trace of the athlete's id."""
    digest = hashlib.sha256(f"{user_id}|{day.isoformat()}|{kind}".encode()).hexdigest()
    return f"{digest[:32]}@endurain"


def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def _fold(line: str) -> str:
    """Cut a content line into lines of at most 75 octets, never inside a UTF-8 character."""
    raw = line.encode()
    parts: list[bytes] = []
    limit = _LINE_OCTETS
    while len(raw) > limit:
        cut = limit
        while raw[cut] & 0xC0 == 0x80:
            cut -= 1
        parts.append(raw[:cut])
        raw = raw[cut:]
        limit = _LINE_OCTETS - 1
    parts.append(raw)
    return b"\r\n ".join(parts).decode()


def render(entries: Iterable[CalendarEntry], user_id: uuid.UUID, now: datetime, name: str) -> str:
    """Write the entries as an iCalendar file, each an all-day event.

    Args:
        entries: The sessions to write.
        user_id: The athlete, hashed into each event's id and written nowhere else.
        now: When the file is written, an aware datetime.
        name: The name the calendar is shown under.

    Returns:
        The file, lines ended by CRLF and folded at 75 octets.
    """
    stamp = now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        f"X-WR-CALNAME:{_escape(name)}",
    ]
    for entry in entries:
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid(user_id, entry.day, entry.kind)}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{entry.day:%Y%m%d}",
            f"DTEND;VALUE=DATE:{entry.day + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{_escape(entry.summary)}",
            f"DESCRIPTION:{_escape(entry.description)}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "".join(f"{_fold(line)}\r\n" for line in lines)
