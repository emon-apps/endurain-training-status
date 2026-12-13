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
    easy_pace: float = 306.0,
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
    return {"day": TODAY.isoformat(), "days": [today, tomorrow], "paces": {"easy": easy_pace}}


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
    run = ts_planned_run_utils.planned_run(suggestion("quality", session=session("vo2max")), TODAY, "en")

    assert run == ts_contracts.PlannedRun(
        day=TODAY,
        kind="quality",
        name="VO2max: 6 × 1 min 30",
        steps=[
            ts_contracts.PlannedStep(kind="warmup", seconds=1110, until_lap=True),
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


def test_only_the_warmup_of_a_quality_session_ends_on_the_lap_button():
    run = ts_planned_run_utils.planned_run(suggestion("quality", session=session("vo2max")), TODAY, "en")

    steps = [run.steps[0], *run.steps[1].steps, run.steps[2]]
    assert [(s.kind, s.until_lap) for s in steps] == [
        ("warmup", True),
        ("interval", False),
        ("recovery", False),
        ("cooldown", False),
    ]
    assert run.steps[0].seconds == 1110


def test_a_threshold_pace_becomes_a_band_around_it():
    run = ts_planned_run_utils.planned_run(
        suggestion("quality", session=session("threshold", reps=3, rep_seconds=600, pace_slow=232, pace_fast=232)),
        TODAY,
        "fr",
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
        TODAY,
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
    run = ts_planned_run_utils.planned_run(suggestion("easy", minutes=35), TODAY, "en")

    assert run == ts_contracts.PlannedRun(
        day=TODAY, kind="easy", name="Easy run", steps=[ts_contracts.PlannedStep(kind="run", seconds=2100)]
    )


def test_a_long_run_is_one_distance_step():
    run = ts_planned_run_utils.planned_run(suggestion("long", minutes=64, distance_km=12.5452764), TODAY, "en")

    assert run == ts_contracts.PlannedRun(
        day=TODAY, kind="long", name="Long run", steps=[ts_contracts.PlannedStep(kind="run", metres=12500)]
    )


def long_blocks(**more) -> dict:
    base = {
        "reps": 3,
        "rep_seconds": 900,
        "recovery_seconds": 180,
        "pace_slow": 262.4,
        "pace_fast": 249.6,
        "warmup_seconds": 1800,
        "cooldown_seconds": 1650,
    }
    return session("steady", main=False, **base) | more


def test_a_long_run_with_blocks_runs_easy_then_the_blocks_then_easy_to_its_distance():
    day = suggestion("long", minutes=90, distance_km=16.5, session=long_blocks())

    run = ts_planned_run_utils.planned_run(day, TODAY, "en")

    assert run == ts_contracts.PlannedRun(
        day=TODAY,
        kind="long",
        name="Long run: 3 × 15 min at marathon pace",
        steps=[
            ts_contracts.PlannedStep(kind="run", seconds=1800),
            ts_contracts.PlannedRepeat(
                times=3,
                steps=[
                    ts_contracts.PlannedStep(kind="interval", seconds=900, pace_slow=262, pace_fast=250),
                    ts_contracts.PlannedStep(kind="recovery", seconds=180),
                ],
            ),
            # 1650 s at 5.1 min/km is 5392 m
            ts_contracts.PlannedStep(kind="run", metres=5400),
        ],
    )
    assert not run.steps[0].until_lap


def test_the_easy_end_of_a_long_run_with_blocks_is_rounded_to_100_m():
    def tail(cooldown_seconds: int) -> int | None:
        day = suggestion("long", distance_km=16.5, session=long_blocks(cooldown_seconds=cooldown_seconds))
        return ts_planned_run_utils.planned_run(day, TODAY, "en").steps[-1].metres

    assert (tail(1530), tail(1600), tail(1650)) == (5000, 5200, 5400)


def test_the_easy_end_of_a_long_run_with_blocks_is_counted_at_the_runner_s_easy_pace():
    day = suggestion("long", distance_km=16.5, session=long_blocks(), easy_pace=360.0)

    # 1650 s at 6 min/km is 4583 m
    assert ts_planned_run_utils.planned_run(day, TODAY, "en").steps[-1].metres == 4600


def test_surges_on_a_long_run_keep_their_pace_range_and_jogs():
    day = suggestion(
        "long",
        distance_km=16,
        session=long_blocks(
            type="surges", reps=6, rep_seconds=30, recovery_seconds=90, pace_slow=213.69, pace_fast=205.41
        ),
    )

    assert ts_planned_run_utils.planned_run(day, TODAY, "en").steps[1] == ts_contracts.PlannedRepeat(
        times=6,
        steps=[
            ts_contracts.PlannedStep(kind="interval", seconds=30, pace_slow=214, pace_fast=205),
            ts_contracts.PlannedStep(kind="recovery", seconds=90),
        ],
    )


def test_a_day_to_come_gets_its_own_run_on_its_own_day():
    run = ts_planned_run_utils.planned_run(suggestion("quality", session=session("vo2max")), date(2026, 11, 28), "en")

    assert run == ts_contracts.PlannedRun(
        day=date(2026, 11, 28),
        kind="easy",
        name="Easy run",
        steps=[ts_contracts.PlannedStep(kind="run", seconds=30 * 60)],
    )


@pytest.mark.parametrize(
    ("kind", "more"),
    [
        pytest.param("quality", {"session": session("vo2max")}, id="quality"),
        pytest.param("long", {"session": long_blocks(), "distance_km": 16.5}, id="long-with-blocks"),
        pytest.param("long", {"distance_km": 16.5}, id="long-with-its-distance"),
    ],
)
def test_a_session_or_a_long_run_of_a_day_to_come_is_built_for_that_day(kind, more):
    planned = suggestion(kind, **more)
    rest = {**planned["days"][0], "kind": "rest", "minutes": 0, "session": None, "distance_km": None}
    planned["days"] = [rest, {**planned["days"][0], "day": "2026-11-28"}]

    run = ts_planned_run_utils.planned_run(planned, date(2026, 11, 28), "en")

    assert run is not None
    assert (run.day, run.kind) == (date(2026, 11, 28), kind)


def test_a_day_the_suggestion_does_not_carry_gets_nothing():
    assert ts_planned_run_utils.planned_run(suggestion("easy"), date(2026, 11, 29), "en") is None


def test_nothing_is_planned_on_a_rest_or_pause_day():
    assert ts_planned_run_utils.planned_run(suggestion("rest", minutes=0), TODAY, "en") is None
    assert ts_planned_run_utils.planned_run(suggestion("pause", minutes=0), TODAY, "en") is None


def test_nothing_is_sent_once_today_is_done():
    done = suggestion("quality", session=session("vo2max"))
    done["days"][0]["is_done"] = True
    long_done = suggestion("long", distance_km=16.5, session=long_blocks())
    long_done["days"][0]["is_done"] = True

    assert ts_planned_run_utils.planned_run(done, TODAY, "en") is None
    assert ts_planned_run_utils.planned_run(long_done, TODAY, "en") is None


DAYS = {
    "a session": suggestion("quality", session=session("pace_5k", reps=4, rep_seconds=300)),
    "a quality day without its session": suggestion("quality"),
    "a long run with its distance": suggestion("long", minutes=64, distance_km=12.5),
    "a long run without its distance": suggestion("long", minutes=64),
    "a long run with blocks": suggestion("long", distance_km=16.5, session=long_blocks()),
    "a long run with surges": suggestion(
        "long", distance_km=16, session=long_blocks(type="surges", reps=6, rep_seconds=30, recovery_seconds=90)
    ),
    "an easy run": suggestion("easy", minutes=35),
    "an optional easy run": suggestion("easy", minutes=30, optional=True),
}


@pytest.mark.parametrize(
    ("day", "french", "english"),
    [
        ("a session", "Allure 5 km : 4 × 5 min", "5 km pace: 4 × 5 min"),
        ("a quality day without its session", "Séance", "Session"),
        ("a long run with its distance", "Sortie longue", "Long run"),
        ("a long run without its distance", "Sortie longue", "Long run"),
        (
            "a long run with blocks",
            "Sortie longue : 3 × 15 min à l'allure marathon",
            "Long run: 3 × 15 min at marathon pace",
        ),
        ("a long run with surges", "Sortie longue : 6 accélérations de 30 s", "Long run: 6 surges of 30 s"),
        ("an easy run", "Footing facile", "Easy run"),
        # the run recorded under this name was run, so it is not "or rest"
        ("an optional easy run", "Footing facile", "Easy run"),
    ],
)
def test_the_run_is_named_after_the_day_s_title_in_the_runner_s_language(day, french, english):
    assert ts_planned_run_utils.planned_run(DAYS[day], TODAY, "fr").name == french
    assert ts_planned_run_utils.planned_run(DAYS[day], TODAY, "en").name == english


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

    assert ts_planned_run_utils.planned_run(day, TODAY, "en").name == name


@pytest.mark.parametrize("language", ["xx", "", None])
def test_a_language_without_its_own_titles_gets_the_english_ones(language):
    day = suggestion("quality", session=session("vo2max"))

    assert ts_planned_run_utils.planned_run(day, TODAY, language).name == "VO2max: 6 × 1 min 30"


@pytest.mark.parametrize("language", ["fr", "en"])
@pytest.mark.parametrize("day", list(DAYS))
def test_no_name_carries_the_app_s_name_or_a_no_break_space(day, language):
    name = ts_planned_run_utils.planned_run(DAYS[day], TODAY, language).name

    assert "Endurain" not in name
    assert "\u00a0" not in name


def test_a_race_pace_session_is_named_race_pace_and_keeps_its_pace_range():
    day = suggestion(
        "quality",
        session=session("pace_race", reps=3, rep_seconds=480, recovery_seconds=90, pace_slow=236.0, pace_fast=230.0),
    )

    assert ts_planned_run_utils.planned_run(day, TODAY, "fr").name == "Allure de course : 3 × 8 min"
    run = ts_planned_run_utils.planned_run(day, TODAY, "en")
    assert run.name == "Race pace: 3 × 8 min"
    rep = run.steps[1].steps[0]
    assert (rep.kind, rep.seconds, rep.pace_slow, rep.pace_fast) == ("interval", 480, 236, 230)
