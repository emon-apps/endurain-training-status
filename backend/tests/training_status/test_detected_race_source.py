"""A run is read as a race from its pulse only when the maximum heart rate was given; a marked race always counts."""

import dataclasses
import json
from datetime import timedelta

import pytest

from modules.training_status import predict, service, status

from . import histories
from .helpers import activity
from .histories import END

BEGINNER_SPEED = 1000 / 391  # m/s, 6'31/km
RACE_FIELDS = ("seconds", "low", "high")


def footings(bpm: int, runs: int = 26, **fields) -> list[status.Activity]:
    """Forty minutes every other day at one wrist pulse, with their best stretches, as a beginner records them."""
    first = END - timedelta(days=2 * (runs - 1))
    return [
        activity(
            first + timedelta(days=2 * k),
            1 + k,
            minutes=40,
            bpm=bpm,
            hr_source="optical",
            distance=40 * 60 * BEGINNER_SPEED,
            efforts=dict.fromkeys((720, 1200, 1800), BEGINNER_SPEED),
            effort_hr=dict.fromkeys((720, 1200, 1800), float(bpm)),
            **fields,
        )
        for k in range(runs)
    ]


def shown(activities: list[status.Activity], hr_max: float, source: str) -> dict:
    body, _, _ = service.compute_status(activities, histories.health(END), hr_max, source, "male", END)
    return json.loads(json.dumps(body, default=str))


def computed(activities: list[status.Activity], hr_max: float, source: str) -> status.StatusComputation:
    comp = status.StatusComputation(activities, histories.health(END), hr_max, "male", END, hr_max_source=source)
    comp.compute_loads()
    return comp


def anchored(activities: list[status.Activity], hr_max: float, source: str) -> bool:
    comp = computed(activities, hr_max, source)
    series = comp.daily_series()
    return (
        predict.track_level(
            comp.efforts(), comp.first_day.toordinal(), END.toordinal(), series["long"], series["daily"]
        )
        .days[-1]
        .anchored
    )


GUESSED = [
    pytest.param(180.0, 160, "age", id="age"),
    pytest.param(185.0, 165, "default", id="default"),
]


@pytest.mark.parametrize(("hr_max", "bpm", "source"), GUESSED)
def test_a_guessed_maximum_reads_no_footing_as_a_race(hr_max, bpm, source):
    runs = footings(bpm)
    body = shown(runs, hr_max, source)

    assert all(a["hard"] for a in body["activities"])
    assert [a["race"] for a in body["activities"]] == [False] * len(runs)
    assert body["races"] == []
    assert not anchored(runs, hr_max, source)


@pytest.mark.parametrize(("hr_max", "bpm", "source"), GUESSED)
def test_a_guessed_maximum_gives_the_level_of_the_same_runs_marked_as_training(hr_max, bpm, source):
    read = shown(footings(bpm), hr_max, source)["predictions"]
    marked = shown(footings(bpm, is_race=False), hr_max, source)["predictions"]

    assert read["evidence_day"] == marked["evidence_day"]
    for name, race in marked["races"].items():
        assert {k: read["races"][name][k] for k in RACE_FIELDS} == {k: race[k] for k in RACE_FIELDS}


@pytest.mark.parametrize(("hr_max", "bpm", "_source"), GUESSED)
def test_a_given_maximum_still_reads_hard_footings_as_races_that_anchor_the_level(hr_max, bpm, _source):
    runs = footings(bpm)
    body = shown(runs, hr_max, "profile")

    assert [a["race"] for a in body["activities"]] == [True] * len(runs)
    assert len(body["races"]) == len(runs)
    assert anchored(runs, hr_max, "profile")


@pytest.mark.parametrize("source", ["profile", "age", "default"])
def test_a_marked_race_counts_whatever_the_source_of_the_maximum(source):
    runs = footings(140)
    runs[-1] = dataclasses.replace(runs[-1], is_race=True)

    comp = computed(runs, 180.0, source)

    assert [a.race for a in comp.activities] == [False] * (len(runs) - 1) + [True]
    assert [r["activity_id"] for r in shown(runs, 180.0, source)["races"]] == [runs[-1].activity_id]


def test_a_run_marked_as_training_is_no_race_even_with_a_given_maximum():
    comp = computed(footings(160, is_race=False), 180.0, "profile")

    assert all(a.hard for a in comp.activities)
    assert not any(a.race for a in comp.activities)


def test_a_hard_trail_is_not_read_as_a_race():
    comp = computed(footings(160, sub_sport="trail"), 180.0, "profile")

    assert all(a.hard for a in comp.activities)
    assert not any(a.race for a in comp.activities)
