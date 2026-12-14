"""A block of four weeks: its bounds, its name, and a session read in one line."""

from datetime import date

import pytest

from modules.training_status import block, held
from modules.training_status.block import Climb, Line
from modules.training_status.held import Held, Lap, Recovery, Repetition

from .test_held import SIX_TIMES_TWO


# The 6 × 2 min of 2026-12-04, on the flat: 7 m climbed over the 3529 m of its repetitions, 0.2 %.
def flat_climbs() -> list[Climb]:
    ascents = iter([1, 1, 1, 1, 1, 2])
    return [
        Climb(lap.intensity, lap.metres, next(ascents) if lap.intensity == "active" else 3) for lap in SIX_TIMES_TWO
    ]


# 8 × 40 s up a hill on 2026-12-01, built to its replayed grade: 17 m climbed over each 167 m, 10.2 %.
HILL_LAPS = [
    Lap("warmup", 900.0, 2600.0, 150),
    *[lap for _ in range(8) for lap in (Lap("active", 40.0, 167.0, 172), Lap("recovery", 90.0, 160.0, 165))][:-1],
    Lap("cooldown", 600.0, 1700.0, 150),
]


def hill_climbs() -> list[Climb]:
    return [Climb(lap.intensity, lap.metres, 17 if lap.intensity == "active" else 0) for lap in HILL_LAPS]


@pytest.mark.parametrize(
    ("day", "first", "last"),
    [
        (date(2026, 12, 7), date(2026, 11, 30), date(2026, 12, 27)),
        (date(2026, 11, 30), date(2026, 11, 30), date(2026, 12, 27)),
        (date(2026, 12, 27), date(2026, 11, 30), date(2026, 12, 27)),
        (date(2026, 12, 28), date(2026, 12, 28), date(2027, 1, 24)),
        (date(2026, 10, 4), date(2026, 9, 7), date(2026, 10, 4)),
    ],
)
def test_a_day_lies_in_the_four_weeks_of_its_block(day: date, first: date, last: date) -> None:
    assert block.bounds(day) == (first, last)


def test_only_the_first_monday_of_a_block_opens_it() -> None:
    assert block.opens(date(2026, 11, 30))
    assert not block.opens(date(2026, 12, 7))
    assert block.opens(date(2026, 9, 7))


def kept(phase: str) -> dict[str, object]:
    return {"days": [], "week": {}, "goal": {"kind": "10k", "phase": phase}}


def test_the_block_takes_the_name_of_the_calendar() -> None:
    assert block.name(date(2026, 11, 30), []) == "hills"
    assert block.name(date(2026, 12, 7), [{"days": [], "week": {}}]) == "hills"
    assert block.name(date(2026, 11, 2), []) == "vo2max"


@pytest.mark.parametrize("phase", ["specific", "taper", "race"])
def test_a_block_with_a_week_readying_a_race_has_no_name(phase: str) -> None:
    assert block.name(date(2026, 11, 30), [kept("general"), kept(phase)]) is None


@pytest.mark.parametrize("phase", ["general", "lead", "recovery", "after"])
def test_a_goal_far_off_or_past_leaves_the_name(phase: str) -> None:
    assert block.name(date(2026, 11, 30), [kept(phase)]) == "hills"


def worked(quality: str | None) -> dict[str, object]:
    return {"days": [], "week": {"block": quality, "block_week": 1}}


def test_a_block_chosen_away_from_the_calendar_takes_the_chosen_name() -> None:
    assert block.name(date(2026, 11, 30), [worked("vo2max")] * 28) == "vo2max"


def test_a_block_over_two_qualities_has_no_name() -> None:
    rows = [worked("threshold")] * 14 + [worked("vo2max")] * 14
    assert block.name(date(2026, 11, 30), rows) is None


def test_a_week_whose_quality_changes_on_a_wednesday_leaves_the_block_without_a_name() -> None:
    rows = [worked("hills")] * 9 + [worked("vo2max")] * 5 + [worked("hills")] * 14
    assert block.name(date(2026, 11, 30), rows) is None


def test_a_pause_counts_neither_for_nor_against_the_quality() -> None:
    pauses = [worked(None), {"days": [], "week": {}}, {"days": []}, {"days": [], "week": None}]
    assert block.name(date(2026, 11, 30), [worked("vo2max"), *pauses, worked("vo2max")]) == "vo2max"


def test_a_block_left_to_the_calendar_keeps_its_name() -> None:
    assert block.name(date(2026, 11, 30), [worked("hills")] * 28) == "hills"
    assert block.name(date(2026, 11, 2), [worked("vo2max")] * 28) == "vo2max"


def test_a_chosen_block_with_a_week_readying_a_race_has_no_name() -> None:
    race = {**worked("vo2max"), "goal": {"kind": "10k", "phase": "specific"}}
    assert block.name(date(2026, 11, 30), [worked("vo2max")] * 21 + [race]) is None


def test_hills_are_told_by_the_climb_of_the_repetitions() -> None:
    assert block.uphill(hill_climbs())
    assert not block.uphill(flat_climbs())
    assert not block.uphill([Climb(lap.intensity, lap.metres, None) for lap in HILL_LAPS])


@pytest.mark.parametrize(("ascent", "hills"), [(31, True), (30, True), (29, False)])
def test_hills_start_at_three_metres_climbed_in_a_hundred(ascent: int, hills: bool) -> None:
    laps = [
        Climb("warmup", 2000.0, 0),
        Climb("active", 400.0, ascent - 10),
        Climb("recovery", 300.0, 0),
        Climb("interval", 600.0, 10),
    ]
    assert block.uphill(laps) is hills


@pytest.mark.parametrize("rest", ["warmup", "recovery", "rest", "cooldown", None])
def test_the_climb_outside_the_repetitions_does_not_make_hills(rest: str | None) -> None:
    climbs = [Climb(lap.intensity, lap.metres, 0) for lap in SIX_TIMES_TWO] + [Climb(rest, 1000.0, 400)]
    assert not block.uphill(climbs)


def test_the_climb_of_the_warm_up_does_not_make_hills() -> None:
    climbs = [Climb(lap.intensity, lap.metres, 400 if lap.intensity == "warmup" else 0) for lap in SIX_TIMES_TWO]
    assert not block.uphill(climbs)


@pytest.mark.parametrize(
    "laps",
    [[], [Climb("warmup", 1000.0, 200), Climb("cooldown", 500.0, 100)], [Climb("active", 0.0, 5)]],
    ids=["no-lap", "no-work-lap", "work-without-metres"],
)
def test_a_run_without_work_is_not_hills(laps: list[Climb]) -> None:
    assert not block.uphill(laps)


def test_a_session_reads_as_one_line() -> None:
    reading = held.read(SIX_TIMES_TWO)
    assert reading is not None
    line = block.line(reading, uphill=False)
    assert line == Line(repetitions=6, shortest=120.0, longest=120.0, seconds=720.0, metres=3529.0, max_bpm=177)
    assert line.metres is not None
    pace = line.seconds / line.metres * 1000
    assert f"{int(pace // 60)}:{int(pace % 60):02d}" == "3:24"


def test_the_line_reads_every_repetition_not_only_the_first_or_last() -> None:
    reading = Held(
        warmup_seconds=600.0,
        cooldown_seconds=600.0,
        repetitions=[
            Repetition(90.0, 400.0, 170),
            Repetition(130.0, 600.0, 181),
            Repetition(60.0, 300.0, None),
            Repetition(100.0, 450.0, 175),
        ],
        recoveries=[Recovery(60.0, 150.0)] * 3,
    )
    assert block.line(reading, uphill=False) == Line(
        repetitions=4, shortest=60.0, longest=130.0, seconds=380.0, metres=1750.0, max_bpm=181
    )


def test_a_repetition_cut_short_still_counts() -> None:
    laps = list(SIX_TIMES_TWO)
    laps[3] = Lap("active", 60.0, 300.0, 160)
    reading = held.read(laps)
    assert reading is not None
    line = block.line(reading, uphill=False)
    assert (line.repetitions, line.shortest, line.longest, line.seconds) == (6, 60.0, 120.0, 660.0)


def test_hills_give_no_metres() -> None:
    reading = held.read(HILL_LAPS)
    assert reading is not None
    line = block.line(reading, uphill=True)
    assert (line.repetitions, line.seconds, line.metres, line.max_bpm) == (8, 320.0, None, 172)


def test_without_a_heart_rate_the_line_has_none() -> None:
    reading = held.read([Lap(lap.intensity, lap.seconds, lap.metres, None) for lap in SIX_TIMES_TWO])
    assert reading is not None
    assert block.line(reading, uphill=False).max_bpm is None
