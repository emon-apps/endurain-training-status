"""Tests for the lap intensity read from the workout steps of a FIT file."""

from types import SimpleNamespace

import modules.activities.activity_file_import.fit_frames as fit_frames


class TestLabelLapsFromSteps:
    """Tests for label_laps_from_steps."""

    def test_lap_takes_the_intensity_of_its_step(self):
        steps = [
            SimpleNamespace(message_index=0, intensity="warmup"),
            SimpleNamespace(message_index=1, intensity="interval"),
        ]
        laps = [
            {"intensity": None, "wkt_step_index": 0},
            {"intensity": None, "wkt_step_index": 1},
        ]
        fit_frames.label_laps_from_steps(laps, steps)
        assert laps == [{"intensity": "warmup"}, {"intensity": "interval"}]

    def test_recorded_intensity_is_kept(self):
        steps = [SimpleNamespace(message_index=0, intensity="warmup")]
        laps = [{"intensity": "rest", "wkt_step_index": 0}]
        fit_frames.label_laps_from_steps(laps, steps)
        assert laps == [{"intensity": "rest"}]

    def test_lap_without_workout_stays_unlabelled(self):
        laps = [{"intensity": None, "wkt_step_index": None}, {"intensity": None}]
        fit_frames.label_laps_from_steps(laps, [])
        assert laps == [{"intensity": None}, {"intensity": None}]
