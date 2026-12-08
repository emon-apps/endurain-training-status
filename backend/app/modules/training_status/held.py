"""What was held in a programmed session, read on the laps the watch labelled.

Pure: it reads neither the database nor the clock, and gives the same reading replayed on any date.
"""

from collections.abc import Sequence
from itertools import groupby, pairwise
from typing import NamedTuple, Protocol

from .analysis import REST_LAPS, WORK_LAPS

# Replay of 846 programmed repetitions (2026-12-07): 96.7 % lasted their planned length within 2 %, none longer.
TOLERANCE = 0.02

# Each list reads as its first label, so only the labels a list holds count as work or rest.
_WORK, _REST = WORK_LAPS[0], REST_LAPS[0]


class Lap(NamedTuple):
    """One lap as the watch recorded it.

    Attributes:
        intensity: Step the watch gave the lap, if any.
        seconds: Duration on the timer.
        metres: Distance.
        max_bpm: Highest heart rate, if recorded.
    """

    intensity: str | None
    seconds: float
    metres: float
    max_bpm: int | None


class Repetition(NamedTuple):
    """One repetition as it was run.

    Attributes:
        seconds: Duration.
        metres: Distance.
        max_bpm: Highest heart rate of its laps, None when none was recorded.
    """

    seconds: float
    metres: float
    max_bpm: int | None


class Recovery(NamedTuple):
    """What was run between two repetitions.

    Attributes:
        seconds: Duration.
        metres: Distance.
    """

    seconds: float
    metres: float


class Held(NamedTuple):
    """What was held in a session.

    Attributes:
        warmup_seconds: Everything run before the first repetition.
        cooldown_seconds: Everything run after the last repetition.
        repetitions: The repetitions, in the order run; never empty.
        recoveries: What separates each repetition from the next.
    """

    warmup_seconds: float
    cooldown_seconds: float
    repetitions: list[Repetition]
    recoveries: list[Recovery]


class Planned(Protocol):
    """What `beside` reads of a proposed session."""

    @property
    def rep_seconds(self) -> int:
        """Planned duration of each repetition, in seconds."""
        ...


class _Segment(NamedTuple):
    nature: str | None
    seconds: float
    metres: float
    max_bpm: int | None


def _nature(lap: Lap) -> str | None:
    if lap.intensity in WORK_LAPS:
        return _WORK
    if lap.intensity in REST_LAPS:
        return _REST
    return lap.intensity


def _segment(nature: str | None, laps: list[Lap]) -> _Segment:
    beats = [lap.max_bpm for lap in laps if lap.max_bpm is not None]
    return _Segment(
        nature, sum(lap.seconds for lap in laps), sum(lap.metres for lap in laps), max(beats) if beats else None
    )


def read(laps: Sequence[Lap]) -> Held | None:
    """What was held, read on the laps the watch labelled.

    Repetitions are the work segments next to a recovery; failing any, the only work segment of the run when a
    warm-up comes before it. Warm-up, recoveries and cool-down are told apart by where they lie, not by their label.

    Args:
        laps: The laps, in the order they were recorded.

    Returns:
        What was held, or None when the laps give no repetition.
    """
    run = [lap for lap in laps if lap.seconds > 0]
    # The watch also cuts a lap at each kilometre inside a step.
    segments = [_segment(nature, list(group)) for nature, group in groupby(run, key=_nature)]
    natures = [segment.nature for segment in segments]
    reps = [i for i, nature in enumerate(natures) if nature == _WORK and _REST in natures[max(i - 1, 0) : i + 2]]
    if not reps:
        work = [i for i, nature in enumerate(natures) if nature == _WORK]
        if len(work) != 1 or "warmup" not in natures[: work[0]]:
            return None
        reps = work

    gaps = [segments[a + 1 : b] for a, b in pairwise(reps)]
    return Held(
        warmup_seconds=sum(segment.seconds for segment in segments[: reps[0]]),
        cooldown_seconds=sum(segment.seconds for segment in segments[reps[-1] + 1 :]),
        repetitions=[Repetition(segments[i].seconds, segments[i].metres, segments[i].max_bpm) for i in reps],
        recoveries=[Recovery(sum(s.seconds for s in gap), sum(s.metres for s in gap)) for gap in gaps],
    )


def beside(session: Planned, held: Held | None) -> bool:
    """Whether what was held is the proposed session.

    Args:
        session: The proposed session.
        held: What was held, None when the laps gave nothing.

    Returns:
        True when at least half the repetitions last the planned length within TOLERANCE.
    """
    if held is None or not held.repetitions:
        return False
    # Lap times come to the millisecond: rounding there keeps a repetition at exactly 2 % from failing on float error.
    near = sum(
        round(abs(rep.seconds - session.rep_seconds), 3) <= TOLERANCE * session.rep_seconds for rep in held.repetitions
    )
    return 2 * near >= len(held.repetitions)
