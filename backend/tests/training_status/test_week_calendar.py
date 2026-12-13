"""The sessions left to run this week as an iCalendar file: which days it holds, how each reads, how it is written."""

import hashlib
import re
import uuid
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any

import pytest

import core.i18n as core_i18n
import modules.training_status.calendar_utils as ts_calendar_utils
from modules.training_status import service as ts_service
from modules.training_status import strength
from tests._helpers.auth import MOCK_USER_ID, OTHER_USER_ID

from . import histories

MONDAY = date(2026, 11, 23)
NOW = datetime(2026, 11, 23, 7, 5, 9, tzinfo=UTC)


def _day(offset: int, kind: str, minutes: int = 45, **more: Any) -> dict[str, Any]:
    base = {
        "day": (MONDAY + timedelta(days=offset)).isoformat(),
        "is_done": False,
        "kind": kind,
        "minutes": minutes,
        "optional": False,
        "session": None,
        "distance_km": None,
        "km": None,
        "reasons": [],
    }
    return base | more


def _session(kind: str, reps: int, rep: int, recovery: int | None, slow: float | None, fast: float | None) -> dict:
    return {
        "type": kind,
        "reps": reps,
        "rep_seconds": rep,
        "recovery_seconds": recovery,
        "pace_slow": slow,
        "pace_fast": fast,
        "warmup_seconds": 900,
        "cooldown_seconds": 600,
    }


def _strength(slot: str, offset: int, *, done: bool = False) -> dict[str, Any]:
    content = strength.content(slot, 8, (), "threshold", False)
    return {"slot": slot, "is_done": done, **content, "day": (MONDAY + timedelta(days=offset)).isoformat()}


def _suggestion(days: list[dict[str, Any]], sessions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "day": MONDAY.isoformat(),
        "days": days,
        "paces": {"easy": 380.0, "endurance_slow": 372.0, "endurance_fast": 350.0},
        "strength": {"sessions": sessions or []},
    }


def _typical_week() -> dict[str, Any]:
    return _suggestion(
        [
            _day(0, "easy", 40, is_done=True),
            _day(1, "quality", 50, session=_session("vo2max", 6, 90, 90, 213.69, 205.41)),
            _day(2, "easy", 30, optional=True),
            _day(3, "quality", 55, session=_session("threshold", 3, 600, 120, 255.3, 255.3)),
            _day(4, "rest", 0),
            _day(5, "easy", 45, km=7.4),
            _day(6, "long", 100, distance_km=16.0, session=_session("steady", 2, 1200, 300, 285.0, 275.0)),
        ],
        [_strength("a", 1), _strength("b", 4), _strength("a", 0, done=True)],
    )


def _by_day(entries: list[ts_calendar_utils.CalendarEntry]) -> dict[tuple[date, str], ts_calendar_utils.CalendarEntry]:
    return {(e.day, e.kind): e for e in entries}


def _unfolded(text: str) -> list[str]:
    return text.replace("\r\n ", "").split("\r\n")[:-1]


def _wordless(description: str) -> bool:
    return not any(c.isalpha() for c in re.sub(r"(?<![A-Za-z])(min|km|h|s)(?![A-Za-z])", "", description))


# What goes in the file


def test_a_typical_week_holds_each_session_left_to_run_named_and_written_as_the_app_shows_it():
    sa = _strength("a", 1)["minutes"]
    sb = _strength("b", 4)["minutes"]

    entries = ts_calendar_utils.week_entries(_typical_week(), "fr")

    assert entries == [
        ts_calendar_utils.CalendarEntry(
            MONDAY + timedelta(days=1),
            "run",
            "VMA : 6 × 1 min 30",
            "50 min\n6 × 1 min 30 / 1 min 30\n3:34\u20133:25 /km",
        ),
        ts_calendar_utils.CalendarEntry(
            MONDAY + timedelta(days=3), "run", "Seuil : 3 × 10 min", "55 min\n3 × 10 min / 2 min\n4:15 /km"
        ),
        ts_calendar_utils.CalendarEntry(
            MONDAY + timedelta(days=5), "run", "Footing facile", "45 min\n6:12\u20135:50 /km"
        ),
        ts_calendar_utils.CalendarEntry(
            MONDAY + timedelta(days=6),
            "run",
            "Sortie longue : 2 × 20 min à l'allure marathon",
            "16 km\n2 × 20 min / 5 min\n4:45\u20134:35 /km",
        ),
        ts_calendar_utils.CalendarEntry(MONDAY + timedelta(days=1), "strength_a", "Renfo A", f"{sa} min"),
        ts_calendar_utils.CalendarEntry(MONDAY + timedelta(days=4), "strength_b", "Renfo B", f"{sb} min"),
    ]
    assert all(_wordless(e.description) for e in entries)


def test_a_threshold_session_carries_the_single_pace_the_app_shows_not_the_watch_band():
    week = _suggestion([_day(0, "quality", 55, session=_session("threshold", 3, 600, 120, 255.3, 255.3))])

    (entry,) = ts_calendar_utils.week_entries(week, "en")

    assert entry.description.splitlines()[-1] == "4:15 /km"
    assert "4:20" not in entry.description
    assert "4:10" not in entry.description


def test_a_threshold_pace_is_its_slow_end_even_when_the_fast_end_differs():
    week = _suggestion([_day(0, "quality", 55, session=_session("threshold", 3, 600, 120, 255.0, 250.0))])

    (entry,) = ts_calendar_utils.week_entries(week, "en")

    assert entry.description.splitlines()[-1] == "4:15 /km"


def test_a_pace_on_the_half_second_rounds_up_as_the_app_does():
    week = _suggestion([_day(0, "quality", 50, session=_session("vo2max", 6, 90, 90, 212.5, 204.5))])

    (entry,) = ts_calendar_utils.week_entries(week, "en")

    assert entry.description.splitlines()[-1] == "3:33\u20133:25 /km"


def test_a_goal_pace_session_and_a_long_run_with_surges_carry_their_pace():
    week = _suggestion(
        [
            _day(0, "quality", 50, session=_session("pace_5k", 5, 180, 90, 230.0, 224.0)),
            _day(1, "long", 100, distance_km=18.0, session=_session("surges", 6, 30, 90, 240.0, 230.0)),
        ]
    )

    goal, surges = ts_calendar_utils.week_entries(week, "en")

    assert goal.description == "50 min\n5 × 3 min / 1 min 30\n3:50\u20133:44 /km"
    assert surges.description == "18 km\n6 × 30 s / 1 min 30\n4:00\u20133:50 /km"


def test_a_single_repetition_shows_no_recovery_even_when_one_is_planned():
    week = _suggestion([_day(0, "quality", 45, session=_session("threshold", 1, 1200, 120, 255.0, 255.0))])

    (entry,) = ts_calendar_utils.week_entries(week, "en")

    assert entry.description == "45 min\n1 × 20 min\n4:15 /km"


def test_a_long_run_of_ten_kilometres_is_written_without_a_decimal():
    week = _suggestion([_day(0, "long", 65, distance_km=10.0)])

    (entry,) = ts_calendar_utils.week_entries(week, "en")

    assert entry.description == "10 km\n6:12\u20135:50 /km"


def test_a_hill_session_has_no_pace_and_a_single_repetition_no_recovery():
    week = _suggestion(
        [
            _day(0, "quality", 50, session=_session("hills", 8, 60, 90, None, None)),
            _day(1, "quality", 40, session=_session("vo2max", 1, 300, None, 220.0, 220.0)),
        ]
    )

    hills, single = ts_calendar_utils.week_entries(week, "en")

    assert hills.description == "50 min\n8 × 1 min / 1 min 30"
    assert single.description == "40 min\n1 × 5 min\n3:40 /km"


def test_a_long_run_without_blocks_gives_its_distance_and_the_endurance_pace_but_none_on_hills():
    week = _suggestion(
        [
            _day(0, "long", 95, distance_km=8.44),
            _day(1, "long", 80, reasons=[{"code": "long_hills"}]),
            _day(2, "long", 125),
        ]
    )

    flat, hilly, by_time = ts_calendar_utils.week_entries(week, "en")

    assert flat.description == "8.4 km\n6:12\u20135:50 /km"
    assert hilly.description == "1 h 20"
    assert by_time.description == "2 h 05\n6:12\u20135:50 /km"


def test_a_quality_day_without_its_session_gives_its_duration_alone():
    week = _suggestion([_day(0, "quality", 50)])

    (entry,) = ts_calendar_utils.week_entries(week, "en")

    assert entry.description == "50 min"


def test_an_easy_run_without_an_endurance_pace_gives_its_duration_alone():
    week = _suggestion([_day(0, "easy", 30)])
    week["paces"] = {"easy": 380.0, "endurance_slow": None, "endurance_fast": None}

    (entry,) = ts_calendar_utils.week_entries(week, "en")

    assert entry.description == "30 min"


def test_an_optional_day_is_left_out():
    week = _suggestion([_day(0, "easy", 30, optional=True), _day(1, "easy", 40)])

    assert [e.day for e in ts_calendar_utils.week_entries(week, "en")] == [MONDAY + timedelta(days=1)]


def test_a_day_already_run_is_left_out():
    week = _suggestion([_day(0, "quality", 50, is_done=True, session=_session("vo2max", 6, 90, 90, 210, 205))])

    assert ts_calendar_utils.week_entries(week, "en") == []


def test_the_race_day_of_a_race_week_is_left_out():
    week = _suggestion([_day(0, "easy", 20), _day(1, "rest", 0), _day(2, "race", 50, distance_km=10.0)])

    assert [(e.day, e.summary) for e in ts_calendar_utils.week_entries(week, "en")] == [(MONDAY, "Easy run")]


def test_a_paused_week_holds_nothing():
    week = _suggestion([_day(i, "pause", 0) for i in range(7)])

    assert ts_calendar_utils.week_entries(week, "en") == []


def test_a_week_all_run_holds_nothing():
    week = _suggestion([_day(0, "easy", 40, is_done=True), _day(1, "rest", 0)], [_strength("a", 0, done=True)])

    assert ts_calendar_utils.week_entries(week, "en") == []


def test_a_strength_session_after_sunday_is_left_out():
    week = _suggestion([], [_strength("a", 7), _strength("b", 6)])

    assert [e.kind for e in ts_calendar_utils.week_entries(week, "en")] == ["strength_b"]


def test_the_engine_s_own_suggestion_reads_into_entries_from_today_to_sunday():
    day = date(2026, 6, 3)
    activities = histories.training(date(2026, 3, 4), day - timedelta(days=1))
    body, _, _ = ts_service.compute_status(activities, histories.health(day), 190.0, "profile", "male", day)

    entries = ts_calendar_utils.week_entries(body["suggestion"], "fr")

    assert entries
    assert all(day <= e.day <= date(2026, 6, 7) for e in entries)
    assert all(e.summary and _wordless(e.description) for e in entries)


# How the file is written


def _entry(summary: str = "Easy run", day: date = MONDAY, kind: str = "run") -> ts_calendar_utils.CalendarEntry:
    return ts_calendar_utils.CalendarEntry(day, kind, summary, "45 min\n6:12\u20135:50 /km")


def test_the_calendar_lists_its_fields_in_order():
    text = ts_calendar_utils.render([_entry()], MOCK_USER_ID, NOW, "Training status")

    assert _unfolded(text) == [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Endurain//Training status//EN",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:Training status",
        "BEGIN:VEVENT",
        f"UID:{hashlib.sha256(f'{MOCK_USER_ID}|2026-11-23|run'.encode()).hexdigest()[:32]}@endurain",
        "DTSTAMP:20261123T070509Z",
        "DTSTART;VALUE=DATE:20261123",
        "DTEND;VALUE=DATE:20261124",
        "SUMMARY:Easy run",
        "DESCRIPTION:45 min\\n6:12\u20135:50 /km",
        "END:VEVENT",
        "END:VCALENDAR",
    ]


def test_every_line_ends_in_crlf_and_no_bare_line_break_is_left():
    text = ts_calendar_utils.render([_entry(), _entry(kind="strength_a")], MOCK_USER_ID, NOW, "x")

    assert text.endswith("\r\n")
    assert "\r" not in text.replace("\r\n", "")
    assert "\n" not in text.replace("\r\n", "")


def test_the_stamp_is_written_in_utc():
    paris = datetime(2026, 11, 23, 8, 5, 9, tzinfo=timezone(timedelta(hours=1)))

    text = ts_calendar_utils.render([_entry()], MOCK_USER_ID, paris, "x")

    assert "DTSTAMP:20261123T070509Z\r\n" in text


def test_a_value_escapes_backslashes_commas_semicolons_and_line_breaks():
    text = ts_calendar_utils.render([_entry("a,b;c\\d\ne")], MOCK_USER_ID, NOW, "x;y")

    assert "SUMMARY:a\\,b\\;c\\\\d\\ne" in _unfolded(text)
    assert "X-WR-CALNAME:x\\;y" in _unfolded(text)


def _long_title(language: str) -> str:
    """Two of the server's own titles in a language, long enough to fold more than once."""
    steady = core_i18n.t("titles.steady", language, "training_status", reps="6", rep="1 min 30")
    surges = core_i18n.t("titles.surges", language, "training_status", reps="6", rep="1 min 30")
    return f"{steady} · {surges}"


@pytest.mark.parametrize(
    "title",
    [_long_title("el"), f"x{_long_title('el')}", _long_title("uk"), f"x{_long_title('uk')}"],
    ids=["greek", "greek shifted", "cyrillic", "cyrillic shifted"],
)
def test_a_long_title_folds_at_75_bytes_without_cutting_a_character(title):
    text = ts_calendar_utils.render([_entry(title)], MOCK_USER_ID, NOW, title)

    raw = text.encode()
    lines = raw.split(b"\r\n")[:-1]
    assert all(len(line) <= 75 for line in lines)
    assert all(line.decode("utf-8") for line in lines)
    assert sum(len(line) > 70 for line in lines) >= 2
    escaped = title.replace(",", "\\,")
    assert f"SUMMARY:{escaped}" in _unfolded(text)
    assert f"X-WR-CALNAME:{escaped}" in _unfolded(text)


def _uids(text: str) -> list[str]:
    return [line.removeprefix("UID:") for line in _unfolded(text) if line.startswith("UID:")]


def test_a_session_keeps_its_uid_from_one_download_to_the_next():
    first = ts_calendar_utils.render([_entry()], MOCK_USER_ID, NOW, "x")
    later = ts_calendar_utils.render([_entry("Renamed")], MOCK_USER_ID, NOW + timedelta(hours=3), "y")

    assert _uids(first) == _uids(later)
    assert re.fullmatch(r"[0-9a-f]{32}@endurain", _uids(first)[0])


def test_the_uid_differs_by_day_kind_and_user():
    tomorrow = MONDAY + timedelta(days=1)
    mine = ts_calendar_utils.render(
        [_entry(), _entry(day=tomorrow), _entry(kind="strength_a"), _entry(kind="strength_b")], MOCK_USER_ID, NOW, "x"
    )
    theirs = ts_calendar_utils.render([_entry()], OTHER_USER_ID, NOW, "x")

    assert len(set(_uids(mine))) == 4
    assert _uids(theirs)[0] not in _uids(mine)
    assert str(MOCK_USER_ID) not in mine
    assert str(uuid.UUID(int=MOCK_USER_ID.int)).replace("-", "") not in mine


def test_a_race_pace_session_is_named_race_pace_and_carries_its_pace():
    week = _suggestion([_day(0, "quality", 50, session=_session("pace_race", 3, 480, 90, 236.0, 230.0))])

    (french,) = ts_calendar_utils.week_entries(week, "fr")
    (english,) = ts_calendar_utils.week_entries(week, "en")

    assert french.summary == "Allure de course : 3 × 8 min"
    assert english.summary == "Race pace: 3 × 8 min"
    assert english.description == "50 min\n3 × 8 min / 1 min 30\n3:56\u20133:50 /km"
