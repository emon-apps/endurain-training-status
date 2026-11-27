"""The day's suggestion as the steps of a run a watch can guide."""

from datetime import date

import modules.training_status.contracts as ts_contracts
import modules.training_status.planned_run_utils as ts_planned_run_utils

TODAY = date(2026, 11, 27)


def suggestion(kind: str, *, minutes: int = 45, session: dict | None = None, distance_km: float | None = None):
    today = {"day": TODAY.isoformat(), "kind": kind, "minutes": minutes, "session": session, "distance_km": distance_km}
    tomorrow = {"day": "2026-11-28", "kind": "easy", "minutes": 30, "session": None, "distance_km": None}
    return {"day": TODAY.isoformat(), "days": [today, tomorrow]}


def session(kind: str, **more) -> dict:
    base = {
        "type": kind,
        "reps": 6,
        "rep_seconds": 90,
        "recovery_seconds": 90,
        "pace_slow": 213.69,
        "pace_fast": 205.41,
        "warmup_seconds": 1110,
        "cooldown_seconds": 600,
    }
    return base | more


def test_a_vo2max_session_keeps_its_pace_range():
    run = ts_planned_run_utils.planned_run(suggestion("quality", session=session("vo2max")))

    assert run == ts_contracts.PlannedRun(
        day=TODAY,
        kind="quality",
        name="Endurain 6x1:30 3:25-3:34",
        steps=[
            ts_contracts.PlannedStep(kind="warmup", seconds=1110),
            ts_contracts.PlannedRepeat(
                times=6,
                steps=[
                    ts_contracts.PlannedStep(kind="interval", seconds=90, pace_slow=214, pace_fast=205),
                    ts_contracts.PlannedStep(kind="recovery", seconds=90),
                ],
            ),
            ts_contracts.PlannedStep(kind="cooldown", seconds=600),
        ],
    )


def test_a_threshold_pace_becomes_a_band_around_it():
    run = ts_planned_run_utils.planned_run(
        suggestion("quality", session=session("threshold", reps=3, rep_seconds=600, pace_slow=232, pace_fast=232))
    )

    rep = run.steps[1].steps[0]
    assert (rep.pace_slow, rep.pace_fast) == (237, 227)
    assert run.name == "Endurain 3x10:00 3:47-3:57"


def test_hills_are_run_by_feel_with_the_jog_down_as_recovery():
    run = ts_planned_run_utils.planned_run(
        suggestion(
            "quality",
            session=session("hills", reps=8, rep_seconds=40, recovery_seconds=40, pace_slow=None, pace_fast=None),
        )
    )

    assert run.steps[1] == ts_contracts.PlannedRepeat(
        times=8,
        steps=[
            ts_contracts.PlannedStep(kind="interval", seconds=40),
            ts_contracts.PlannedStep(kind="recovery", seconds=40),
        ],
    )
    assert run.name == "Endurain 8x0:40"


def test_an_easy_run_is_one_timed_step():
    run = ts_planned_run_utils.planned_run(suggestion("easy", minutes=35))

    assert run == ts_contracts.PlannedRun(
        day=TODAY, kind="easy", name="Endurain 35 min", steps=[ts_contracts.PlannedStep(kind="run", seconds=2100)]
    )


def test_a_long_run_is_one_distance_step():
    run = ts_planned_run_utils.planned_run(suggestion("long", minutes=64, distance_km=12.5452764))

    assert run == ts_contracts.PlannedRun(
        day=TODAY, kind="long", name="Endurain 12.5 km", steps=[ts_contracts.PlannedStep(kind="run", metres=12500)]
    )


def test_nothing_is_planned_on_a_rest_or_pause_day():
    assert ts_planned_run_utils.planned_run(suggestion("rest", minutes=0)) is None
    assert ts_planned_run_utils.planned_run(suggestion("pause", minutes=0)) is None


def test_nothing_is_sent_once_today_is_done():
    done = suggestion("quality", session=session("vo2max"))
    done["days"][0]["is_done"] = True

    assert ts_planned_run_utils.planned_run(done) is None
