"""A block of four weeks of the calendar, and a session read in one line.

Pure: it reads neither the database nor the clock. The calendar is `suggest.block`'s.
"""

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from typing import Any, NamedTuple

from . import suggest
from .analysis import WORK_LAPS
from .held import Held

# Replay of 2026-12-07: of 174 sessions read, 172 climbed 2.3 % or less of the metres of their repetitions, the
# two hill sessions 9.9 % and 10.2 %.
CLIMB = 0.03


class Climb(NamedTuple):
    """What `uphill` reads of a lap.

    Attributes:
        intensity: Step the watch gave the lap, if any.
        metres: Distance.
        ascent: Height climbed, in metres, None when not recorded.
    """

    intensity: str | None
    metres: float
    ascent: int | None


class Line(NamedTuple):
    """A session in one line.

    Attributes:
        repetitions: How many, cut short ones included.
        shortest: Seconds of the shortest.
        longest: Seconds of the longest.
        seconds: Seconds of work, all repetitions together.
        metres: Metres of work, None uphill where they give no pace.
        max_bpm: Highest heart rate of the repetitions, None when none was recorded.
    """

    repetitions: int
    shortest: float
    longest: float
    seconds: float
    metres: float | None
    max_bpm: int | None


def bounds(day: date) -> tuple[date, date]:
    """First Monday and last Sunday of the block a day lies in.

    Args:
        day: Any day, before the start of the calendar too.

    Returns:
        Its first and last day.
    """
    start = suggest.monday(day)
    first = start - timedelta(weeks=suggest.block(start)[1])
    return first, first + timedelta(weeks=suggest.BLOCK_WEEKS, days=-1)


def opens(start: date) -> bool:
    """Whether a Monday is the first day of a block."""
    return suggest.block(start)[1] == 0


def name(day: date, kept: Iterable[Mapping[str, Any]]) -> str | None:
    """What the block of a day works on, unless a race took one of its weeks or its weeks worked on several.

    Args:
        day: Any day of the block.
        kept: The suggestions kept over the block: the rows, that is the `.values()` of what
            `ts_crud.get_suggestions` returns.

    Returns:
        The quality the kept rows give their week, a row without one (a pause) counting neither for nor against it;
        the quality of the calendar when no row gives one; None when a week of the block readied a race, `plan`
        giving it the race's sessions instead, or when the rows give more than one quality.
    """
    rows = list(kept)
    if any((row.get("goal") or {}).get("phase") in suggest.GOAL_PHASES for row in rows):
        return None
    qualities = {quality for row in rows if (quality := (row.get("week") or {}).get("block"))}
    if len(qualities) > 1:
        return None
    return qualities.pop() if qualities else suggest.block(suggest.monday(day))[0]


def uphill(laps: Sequence[Climb]) -> bool:
    """Whether a run was hills, read on the climb of its work laps.

    Args:
        laps: The laps of the run.

    Returns:
        True when the work laps climbed at least CLIMB of the metres they covered.
    """
    work = [lap for lap in laps if lap.intensity in WORK_LAPS]
    metres = sum(lap.metres for lap in work)
    return metres > 0 and sum(lap.ascent or 0 for lap in work) >= CLIMB * metres


def line(reading: Held, uphill: bool) -> Line:
    """A session in one line.

    Args:
        reading: What was held.
        uphill: Whether the run was hills, as `uphill` reads it.

    Returns:
        The line.
    """
    reps = reading.repetitions
    seconds = [rep.seconds for rep in reps]
    beats = [rep.max_bpm for rep in reps if rep.max_bpm is not None]
    return Line(
        repetitions=len(reps),
        shortest=min(seconds),
        longest=max(seconds),
        seconds=sum(seconds),
        metres=None if uphill else sum(rep.metres for rep in reps),
        max_bpm=max(beats) if beats else None,
    )
