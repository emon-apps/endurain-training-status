"""What was held in a programmed session, read on the laps the watch labelled."""

import pytest

from modules.training_status import held
from modules.training_status import schema as ts_schema
from modules.training_status.held import Held, Lap, Recovery, Repetition

# A 6 × 2 min interval session as a watch records it: timer seconds, metres, max heart rate. The warm-up and the
# cool-down are cut at the kilometre.
SIX_TIMES_TWO = [
    Lap("warmup", 313.4, 1000.0, 127),
    Lap("warmup", 304.4, 1000.0, 135),
    Lap("warmup", 162.1, 575.0, 145),
    Lap("active", 120.0, 585.0, 169),
    Lap("recovery", 120.0, 432.0, 170),
    Lap("active", 120.0, 599.0, 175),
    Lap("recovery", 120.0, 447.0, 174),
    Lap("active", 120.0, 603.0, 177),
    Lap("recovery", 120.0, 421.0, 177),
    Lap("active", 120.0, 587.0, 176),
    Lap("recovery", 120.0, 370.0, 176),
    Lap("active", 120.0, 585.0, 177),
    Lap("recovery", 120.0, 383.0, 177),
    Lap("active", 120.0, 570.0, 177),
    Lap("cooldown", 301.8, 1000.0, 179),
    Lap("cooldown", 138.8, 492.0, 154),
]
SIX_TIMES_TWO_REPETITIONS = [
    Repetition(120.0, 585.0, 169),
    Repetition(120.0, 599.0, 175),
    Repetition(120.0, 603.0, 177),
    Repetition(120.0, 587.0, 176),
    Repetition(120.0, 585.0, 177),
    Repetition(120.0, 570.0, 177),
]
SIX_TIMES_TWO_RECOVERIES = [
    Recovery(120.0, 432.0),
    Recovery(120.0, 447.0),
    Recovery(120.0, 421.0),
    Recovery(120.0, 370.0),
    Recovery(120.0, 383.0),
]
# The proposed session those laps were run against.
SIX_TIMES_TWO_SESSION = ts_schema.SuggestedSession(
    type="vo2max",
    main=True,
    reps=6,
    rep_seconds=120,
    recovery_seconds=120,
    pace_slow=208.0,
    pace_fast=201.0,
    warmup_seconds=780,
    cooldown_seconds=600,
    seconds=2700,
)

# A 6 × 1:30 interval session with its warm-up stopped early, and an unlabelled lap run after the cool-down.
SIX_TIMES_NINETY = [
    Lap("warmup", 551.3, 1949.0, 136),
    Lap("active", 90.0, 421.0, 138),
    Lap("recovery", 90.0, 319.0, 144),
    Lap("active", 90.0, 433.0, 156),
    Lap("recovery", 90.0, 336.0, 172),
    Lap("active", 90.0, 443.0, 173),
    Lap("recovery", 90.0, 330.0, 175),
    Lap("active", 90.0, 441.0, 186),
    Lap("recovery", 90.0, 339.0, 183),
    Lap("active", 90.0, 436.0, 183),
    Lap("recovery", 90.0, 319.0, 183),
    Lap("active", 90.0, 462.0, 183),
    Lap("cooldown", 600.0, 2027.0, 181),
    Lap(None, 183.3, 736.0, 168),
]

# Three repetitions of 8 minutes, each cut at the kilometre.
THREE_TIMES_EIGHT = [
    Lap("warmup", 600.0, 1800.0, 140),
    Lap("active", 300.0, 1000.0, 172),
    Lap("active", 180.0, 610.0, 170),
    Lap("recovery", 120.0, 300.0, 150),
    Lap("active", 300.0, 1000.0, None),
    Lap("active", 180.0, 600.0, 175),
    Lap("recovery", 120.0, 290.0, None),
    Lap("active", 300.0, 1000.0, None),
    Lap("active", 180.0, 590.0, None),
    Lap("cooldown", 400.0, 1200.0, 160),
]


def replaced(laps: list[Lap], index: int, lap: Lap) -> list[Lap]:
    return [lap if i == index else old for i, old in enumerate(laps)]


def with_repetitions(*seconds: float) -> Held:
    return Held(
        warmup_seconds=780.0,
        cooldown_seconds=600.0,
        repetitions=[Repetition(s, 1000 * s / 205, 175) for s in seconds],
        recoveries=[Recovery(120.0, 400.0) for _ in seconds[1:]],
    )


def pace(span: Repetition | Recovery) -> int:
    return round(1000 * span.seconds / span.metres)


def test_a_six_times_two_minutes_session_gives_the_replayed_figures():
    reading = held.read(SIX_TIMES_TWO)

    assert reading is not None
    assert reading.warmup_seconds == pytest.approx(779.9)
    assert reading.cooldown_seconds == pytest.approx(440.6)
    assert reading.repetitions == SIX_TIMES_TWO_REPETITIONS
    assert reading.recoveries == SIX_TIMES_TWO_RECOVERIES
    assert [pace(rep) for rep in reading.repetitions] == [205, 200, 199, 204, 205, 211]
    assert [pace(gap) for gap in reading.recoveries] == [278, 268, 285, 324, 313]


def test_laps_cut_at_the_kilometre_inside_a_repetition_make_one_repetition():
    reading = held.read(THREE_TIMES_EIGHT)

    assert reading is not None
    assert reading.repetitions == [
        Repetition(480.0, 1610.0, 172),
        Repetition(480.0, 1600.0, 175),
        Repetition(480.0, 1590.0, None),
    ]
    assert reading.recoveries == [Recovery(120.0, 300.0), Recovery(120.0, 290.0)]
    assert (reading.warmup_seconds, reading.cooldown_seconds) == (600.0, 400.0)


def test_interval_and_rest_laps_read_as_active_and_recovery_laps():
    relabelled = [
        lap._replace(intensity={"active": "interval", "recovery": "rest"}.get(lap.intensity, lap.intensity))
        for lap in SIX_TIMES_TWO
    ]

    assert held.read(relabelled) is not None
    assert held.read(relabelled) == held.read(SIX_TIMES_TWO)


def test_a_lap_of_no_duration_is_ignored():
    artefact = [*THREE_TIMES_EIGHT[:2], Lap("recovery", 0.0, 0.0, None), *THREE_TIMES_EIGHT[2:]]

    assert held.read(artefact) == held.read(THREE_TIMES_EIGHT)


def test_an_easy_run_sent_to_the_watch_gives_nothing():
    easy = [Lap("active", 300.0 + i, 1000.0, 140) for i in range(8)] + [Lap("active", 140.0, 450.0, 142)]

    assert held.read(easy) is None


def test_work_away_from_any_recovery_counts_to_the_warmup_or_the_cooldown():
    laps = [
        Lap("active", 300.0, 900.0, 130),
        Lap("warmup", 600.0, 1800.0, 140),
        Lap("active", 120.0, 600.0, 170),
        Lap("recovery", 120.0, 400.0, 150),
        Lap("active", 120.0, 610.0, 175),
        Lap("cooldown", 600.0, 1800.0, 150),
        Lap("active", 400.0, 1200.0, 140),
    ]

    assert held.read(laps) == Held(
        warmup_seconds=900.0,
        cooldown_seconds=1000.0,
        repetitions=[Repetition(120.0, 600.0, 170), Repetition(120.0, 610.0, 175)],
        recoveries=[Recovery(120.0, 400.0)],
    )


def test_a_single_repetition_of_30_minutes_cut_at_the_kilometre_is_read():
    laps = [
        Lap("warmup", 330.0, 1000.0, 135),
        Lap("warmup", 270.0, 800.0, 140),
        *[Lap("active", 290.0, 1000.0, 160 + i) for i in range(6)],
        Lap("active", 60.0, 205.0, 162),
        Lap("cooldown", 600.0, 1800.0, 150),
    ]

    reading = held.read(laps)

    assert reading == Held(
        warmup_seconds=600.0,
        cooldown_seconds=600.0,
        repetitions=[Repetition(1800.0, 6205.0, 165)],
        recoveries=[],
    )


def test_a_single_work_segment_without_a_warmup_before_it_gives_nothing():
    laps = [*[Lap("active", 290.0, 1000.0, 160) for _ in range(6)], Lap("cooldown", 600.0, 1800.0, 150)]

    assert held.read(laps) is None


def test_a_warmup_only_after_the_single_work_segment_gives_nothing():
    laps = [*[Lap("active", 290.0, 1000.0, 160) for _ in range(6)], Lap("warmup", 300.0, 900.0, 140)]

    assert held.read(laps) is None


def test_two_work_segments_without_a_recovery_give_nothing():
    laps = [
        Lap("warmup", 600.0, 1800.0, 140),
        Lap("active", 600.0, 2000.0, 165),
        Lap(None, 120.0, 300.0, 150),
        Lap("active", 600.0, 2000.0, 168),
        Lap("cooldown", 300.0, 900.0, 150),
    ]

    assert held.read(laps) is None


def test_warmup_and_recoveries_are_told_apart_by_where_they_lie_not_by_their_label():
    laps = [
        Lap(None, 120.0, 300.0, 110),
        Lap("warmup", 600.0, 1800.0, 140),
        Lap("active", 120.0, 600.0, 170),
        Lap("recovery", 60.0, 200.0, 150),
        Lap(None, 30.0, 90.0, 145),
        Lap("recovery", 30.0, 100.0, 148),
        Lap("active", 120.0, 610.0, 175),
        Lap("cooldown", 300.0, 900.0, 150),
    ]

    assert held.read(laps) == Held(
        warmup_seconds=720.0,
        cooldown_seconds=300.0,
        repetitions=[Repetition(120.0, 600.0, 170), Repetition(120.0, 610.0, 175)],
        recoveries=[Recovery(120.0, 390.0)],
    )


def test_an_unlabelled_lap_after_the_cooldown_counts_to_the_cooldown():
    reading = held.read(SIX_TIMES_NINETY)

    assert reading is not None
    assert reading.warmup_seconds == pytest.approx(551.3)
    assert reading.cooldown_seconds == pytest.approx(783.3)
    assert [rep.max_bpm for rep in reading.repetitions] == [138, 156, 173, 186, 183, 183]
    assert [rep.seconds for rep in reading.repetitions] == [90.0] * 6
    assert len(reading.recoveries) == 5


def test_a_warmup_closed_by_the_lap_button_changes_nothing_to_the_repetitions():
    shortened = replaced(SIX_TIMES_TWO, 2, Lap("warmup", 100.0, 350.0, 141))

    reading = held.read(shortened)

    assert reading is not None
    assert reading.warmup_seconds == pytest.approx(717.8)
    assert reading.repetitions == SIX_TIMES_TWO_REPETITIONS
    assert reading.recoveries == SIX_TIMES_TWO_RECOVERIES


def test_a_cut_repetition_keeps_its_real_duration():
    cut = replaced(SIX_TIMES_TWO, 9, Lap("active", 95.0, 470.0, 174))

    reading = held.read(cut)

    assert reading is not None
    assert [rep.seconds for rep in reading.repetitions] == [120.0, 120.0, 120.0, 95.0, 120.0, 120.0]
    assert reading.repetitions[3] == Repetition(95.0, 470.0, 174)


def test_the_proposed_session_is_beside_what_was_held():
    assert held.beside(SIX_TIMES_TWO_SESSION, held.read(SIX_TIMES_TWO)) is True


def test_one_cut_repetition_of_six_is_still_the_proposed_session():
    cut = replaced(SIX_TIMES_TWO, 9, Lap("active", 95.0, 470.0, 174))

    assert held.beside(SIX_TIMES_TWO_SESSION, held.read(cut)) is True


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        ((95.0, 95.0, 95.0, 120.0, 120.0, 120.0), True),
        ((95.0, 95.0, 95.0, 95.0, 120.0, 120.0), False),
        ((122.4,) * 6, True),
        ((117.6,) * 6, True),
        ((123.0,) * 6, False),
        ((117.0,) * 6, False),
    ],
)
def test_at_least_half_the_repetitions_last_the_planned_length_within_the_tolerance(seconds, expected):
    assert held.beside(SIX_TIMES_TWO_SESSION, with_repetitions(*seconds)) is expected


def test_another_session_is_not_beside_the_proposed_one():
    eight_times_forty = SIX_TIMES_TWO_SESSION.model_copy(update={"type": "hills", "reps": 8, "rep_seconds": 40})

    assert held.beside(eight_times_forty, held.read(THREE_TIMES_EIGHT)) is False


def test_nothing_held_is_not_beside_the_proposed_session():
    assert held.beside(SIX_TIMES_TWO_SESSION, None) is False


def test_no_repetition_is_not_beside_the_proposed_session():
    assert held.beside(SIX_TIMES_TWO_SESSION, with_repetitions()) is False
