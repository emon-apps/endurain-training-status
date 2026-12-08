"""Two real sessions on the 333.3 m track of Orsay, kept out of the repository (skipped when missing).

493: 13 laps of lane 1 timed by hand at the line. 1711: 25 laps of lane 4, 8 892 m.
"""

import os
from pathlib import Path

import numpy as np
import pytest

from modules.activities.activity_track import geometry

FOLDER = Path(os.environ.get("TS_FIXTURES", Path(__file__).resolve().parents[4] / "research/audit/fixtures"))
pytestmark = pytest.mark.skipif(not (FOLDER / "track_lock_493.npz").is_file(), reason="real sessions not available")

ORSAY = geometry.Shape(lat=48.701040, lon=2.199730, heading_deg=87.64, straight_m=57.18, radius_m=34.84)


def recording(name: str) -> dict:
    with np.load(FOLDER / f"track_lock_{name}.npz") as data:
        return {key: data[key] for key in data.files}


@pytest.fixture(params=["known", "learned"])
def shape_of(request):
    def pick(data: dict, lane: int) -> geometry.Shape:
        if request.param == "known":
            return ORSAY
        learned = geometry.learn(data["lat"], data["lon"], 333.3, lane)
        assert learned is not None
        return learned

    return pick


def test_25_laps_of_lane_4(shape_of):
    data = recording("1711")
    laid = geometry.lay(data["times"], data["lat"], data["lon"], shape_of(data, 4), 4)
    assert laid.projection.along_m[-1] == pytest.approx(8892, rel=0.005)
    assert data["times"][laid.start] == pytest.approx(379, abs=5)
    assert data["times"][laid.end] == pytest.approx(2758, abs=5)


def test_laps_timed_by_hand(shape_of):
    data = recording("493")
    times = data["times"]
    laid = geometry.lay(times, data["lat"], data["lon"], shape_of(data, 1), 1)
    part = times[laid.start : laid.end + 1]
    presses = data["presses"]
    lap = laid.shape.lap_m(1)
    run = np.interp(presses, part, laid.projection.along_m)
    # pace of each lap within 1.5 %
    assert np.abs(lap / np.diff(run) - 1).max() <= 0.015
    # the time a lap of the lane is run, against the press at the line
    cuts = np.interp(run[0] + np.arange(1, len(presses)) * lap, laid.projection.along_m, part)
    assert (cuts - presses[1:]).std() <= 1.5


@pytest.mark.parametrize("name", ["493", "1711"])
def test_a_real_session_is_lockable_without_a_known_track(name):
    data = recording(name)
    assert geometry.lockable(data["times"], data["lat"], data["lon"], [])
