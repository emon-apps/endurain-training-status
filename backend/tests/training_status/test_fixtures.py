"""Real recordings and a real history, frozen: the engine must keep reading them the same way."""

from datetime import datetime

import pytest

from modules.training_status import analysis, service

from . import frozen
from .helpers import computation
from .test_robustness import all_finite

pytestmark = frozen.needs_fixtures

RECORDINGS = (11, 823, 1704, 148, 3, 1475, 283, 220)


def analysed(activity_id: int):
    loaded, meta = frozen.load_track(activity_id)
    return loaded, analysis.analyse(loaded, meta["hr_max"]), meta


def loaded_alone(result, meta):
    """Load of the session on its own: resting heart rate at its default, no history to borrow from."""
    item = frozen.as_activity(result, datetime.fromisoformat(meta["start"]).date())
    computation([item], today=item.day)
    return item


@pytest.mark.parametrize("activity_id", RECORDINGS)
def test_recording_is_read_as_before(activity_id):
    _, result, meta = analysed(activity_id)
    item = loaded_alone(result, meta)
    out = {**result.to_dict(), "load": item.trimp, "load_method": item.method, "hard": item.hard}
    assert all_finite(out)
    frozen.check(f"expected_{activity_id}.json", out)


def test_easy_run_with_a_chest_strap():
    _, result, meta = analysed(11)
    assert result.hr_source == "strap" and result.hr_flags == {} and result.hr_score == 1.0
    assert len(result.blocks) >= 10
    assert loaded_alone(result, meta).method == "strap"


def test_track_intervals():
    _, result, _ = analysed(823)
    assert result.hr_source == "strap" and result.hr_score == 1.0
    # Six times two minutes at 3:30 per km, jogged very slowly in between: the stride doubles, the cadence
    # hardly moves, and the heart rate shows the repetitions are real.
    assert 1000 / result.efforts[120] < 245
    assert result.speed_score > 0.85
    # The bins the analysis stored when its floor was 3.5 m/s: the jogs between the repetitions are stored too.
    old_floor = round(3.5 / analysis.SPEED_BIN)
    assert 580 <= sum(sec for b, sec in result.fast_seconds.items() if b >= old_floor) <= 800


def test_trail_run_with_a_long_pause():
    loaded, result, _ = analysed(1704)
    assert result.hr_source == "optical" and result.blocks == []
    assert result.minutes * 60 < 0.8 * loaded.n
    assert result.stopped_share > 0.2
    assert result.moving_seconds < result.minutes * 60


def test_marathon_with_wrist_heart_rate():
    _, result, _ = analysed(148)
    assert result.distance == pytest.approx(42383, abs=50)
    assert set(result.efforts) == {d for d in analysis.efforts.DURATIONS_S if d <= 9000}
    assert 240 < 1000 / result.efforts[9000] < 250
    assert result.effort_hr[9000] == pytest.approx(165, abs=2)


def test_multisport_segment_has_its_own_distance():
    loaded, result, _ = analysed(3)
    assert loaded.dist[0] > 5000, "the segment starts where the file had got to"
    assert result.distance == pytest.approx(1204, abs=5)


def test_wrong_altitude_is_flagged_and_gives_no_inflated_effort():
    _, result, _ = analysed(1475)
    assert result.speed_flags["grade"] > 100
    assert 1000 / result.efforts[720] > 330


def test_run_without_heart_rate():
    _, result, meta = analysed(283)
    assert result.hr_source == "none" and result.hr_seconds == {} and result.hr_score == 0.0
    assert result.efforts, "the speed is still usable"
    item = loaded_alone(result, meta)
    # analysed alone, its sport has no heart rate history to borrow from
    assert item.method == "assumed" and item.trimp > 0.0


def test_strength_session_with_a_chest_strap():
    loaded, result, meta = analysed(220)
    assert result.sport == "strength" and result.hr_flags == {}
    assert result.efforts == {} and result.fast_seconds == {} and result.distance == 0.0
    assert sum(result.hr_seconds.values()) == loaded.n
    assert loaded_alone(result, meta).trimp > 0


@pytest.fixture(scope="module")
def inputs():
    return frozen.load_status_inputs()


def test_status_of_the_freeze_day_is_unchanged(inputs):
    body, summaries, context = service.compute_status(
        inputs["activities"],
        inputs["health"],
        inputs["hr_max"],
        inputs["hr_max_source"],
        inputs["sex"],
        inputs["today"],
        inputs["easy_hr"],
    )
    assert all_finite(frozen.as_json(body))
    assert len(summaries) == len(inputs["activities"])
    frozen.check("status_expected.json", {**body, "context": context})
