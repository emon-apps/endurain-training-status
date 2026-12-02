"""The day's suggestion as the steps of a run a watch can guide, named after its title in the app."""

from datetime import date

import pytest

import modules.training_status.contracts as ts_contracts
import modules.training_status.planned_run_utils as ts_planned_run_utils

TODAY = date(2026, 11, 27)


def suggestion(
    kind: str,
    *,
    minutes: int = 45,
    session: dict | None = None,
    distance_km: float | None = None,
    optional: bool = False,
):
    today = {
        "day": TODAY.isoformat(),
        "kind": kind,
        "minutes": minutes,
        "session": session,
        "distance_km": distance_km,
        "optional": optional,
    }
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
    run = ts_planned_run_utils.planned_run(suggestion("quality", session=session("vo2max")), "en")

    assert run == ts_contracts.PlannedRun(
        day=TODAY,
        kind="quality",
        name="VO2max: 6 × 1 min 30",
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
        suggestion("quality", session=session("threshold", reps=3, rep_seconds=600, pace_slow=232, pace_fast=232)), "fr"
    )

    rep = run.steps[1].steps[0]
    assert (rep.pace_slow, rep.pace_fast) == (237, 227)
    assert run.name == "Seuil : 3 × 10 min"


def test_hills_are_run_by_feel_with_the_jog_down_as_recovery():
    run = ts_planned_run_utils.planned_run(
        suggestion(
            "quality",
            session=session("hills", reps=8, rep_seconds=40, recovery_seconds=40, pace_slow=None, pace_fast=None),
        ),
        "fr",
    )

    assert run.steps[1] == ts_contracts.PlannedRepeat(
        times=8,
        steps=[
            ts_contracts.PlannedStep(kind="interval", seconds=40),
            ts_contracts.PlannedStep(kind="recovery", seconds=40),
        ],
    )
    assert run.name == "Côtes : 8 × 40 s"


def test_an_easy_run_is_one_timed_step():
    run = ts_planned_run_utils.planned_run(suggestion("easy", minutes=35), "en")

    assert run == ts_contracts.PlannedRun(
        day=TODAY, kind="easy", name="Easy run", steps=[ts_contracts.PlannedStep(kind="run", seconds=2100)]
    )


def test_a_long_run_is_one_distance_step():
    run = ts_planned_run_utils.planned_run(suggestion("long", minutes=64, distance_km=12.5452764), "en")

    assert run == ts_contracts.PlannedRun(
        day=TODAY, kind="long", name="Easy long run", steps=[ts_contracts.PlannedStep(kind="run", metres=12500)]
    )


def test_nothing_is_planned_on_a_rest_or_pause_day():
    assert ts_planned_run_utils.planned_run(suggestion("rest", minutes=0), "en") is None
    assert ts_planned_run_utils.planned_run(suggestion("pause", minutes=0), "en") is None


def test_nothing_is_sent_once_today_is_done():
    done = suggestion("quality", session=session("vo2max"))
    done["days"][0]["is_done"] = True

    assert ts_planned_run_utils.planned_run(done, "en") is None


DAYS = {
    "a session": suggestion("quality", session=session("pace_5k", reps=4, rep_seconds=300)),
    "a quality day without its session": suggestion("quality"),
    "a long run with its distance": suggestion("long", minutes=64, distance_km=12.5),
    "a long run without its distance": suggestion("long", minutes=64),
    "an easy run": suggestion("easy", minutes=35),
    "an optional easy run": suggestion("easy", minutes=30, optional=True),
}


@pytest.mark.parametrize(
    ("day", "french", "english"),
    [
        ("a session", "Allure 5 km : 4 × 5 min", "5 km pace: 4 × 5 min"),
        ("a quality day without its session", "Séance", "Session"),
        ("a long run with its distance", "Sortie longue facile", "Easy long run"),
        ("a long run without its distance", "Sortie longue facile", "Easy long run"),
        ("an easy run", "Footing facile", "Easy run"),
        # the run recorded under this name was run, so it is not "or rest"
        ("an optional easy run", "Footing facile", "Easy run"),
    ],
)
def test_the_run_is_named_after_the_day_s_title_in_the_runner_s_language(day, french, english):
    assert ts_planned_run_utils.planned_run(DAYS[day], "fr").name == french
    assert ts_planned_run_utils.planned_run(DAYS[day], "en").name == english


@pytest.mark.parametrize(
    ("rep_seconds", "name"),
    [
        (40, "Threshold: 3 × 40 s"),
        (90, "Threshold: 3 × 1 min 30"),
        (480, "Threshold: 3 × 8 min"),
        (3600, "Threshold: 3 × 1 h 00"),
        (3900, "Threshold: 3 × 1 h 05"),
    ],
)
def test_a_repetition_is_written_as_the_app_writes_it(rep_seconds, name):
    day = suggestion("quality", session=session("threshold", reps=3, rep_seconds=rep_seconds))

    assert ts_planned_run_utils.planned_run(day, "en").name == name


@pytest.mark.parametrize("language", ["de", "xx", "", None])
def test_a_language_without_its_own_titles_gets_the_english_ones(language):
    day = suggestion("quality", session=session("vo2max"))

    assert ts_planned_run_utils.planned_run(day, language).name == "VO2max: 6 × 1 min 30"


@pytest.mark.parametrize("language", ["fr", "en"])
@pytest.mark.parametrize("day", list(DAYS))
def test_no_name_carries_the_app_s_name_or_a_no_break_space(day, language):
    name = ts_planned_run_utils.planned_run(DAYS[day], language).name

    assert "Endurain" not in name
    assert "\u00a0" not in name
