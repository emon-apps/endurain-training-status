"""The strength sessions of the week: what counts, the level, the content, the duration and the day given."""

from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any, get_args

import pytest
from garminconnect.exercises import EXERCISES
from hypothesis import given, settings
from hypothesis import strategies as st

from modules.training_status import schema, service, strength, suggest

from . import histories
from .helpers import activity

MONDAY = date(2026, 11, 30)  # an even week from the cycle start
EVEN = (MONDAY - suggest.CYCLE_START).days // 7
USUAL = ("easy", "quality", "easy", "easy", "quality", "easy", "long")  # Monday to Sunday
BLOCKS = ("threshold", "vo2max", "hills")
ALL_EQUIPMENT = [
    [code for i, code in enumerate(strength.EQUIPMENT) if bits >> i & 1] for bits in range(2 ** len(strength.EQUIPMENT))
]


def lift(day: date, activity_id: int = 1, minutes: float = 40.0, **fields):
    return activity(day, activity_id, minutes, sport="strength", **fields)


def history(n: int, end: date) -> list:
    """n sessions four days apart up to `end`: never more than two in a week, never a long gap."""
    return [lift(end - timedelta(days=4 * k), 100 + k) for k in range(n)]


def heavy_history() -> list:
    return history(10, MONDAY - timedelta(days=1))


def kinds(today: date, week: tuple[str, ...] = USUAL) -> dict[date, str]:
    start = today - timedelta(days=today.weekday())
    return {start + timedelta(days=i): k for i, k in enumerate(week) if start + timedelta(days=i) >= today}


def plan(today: date, activities: list | None = None, **more) -> list[dict[str, Any]]:
    start = today - timedelta(days=today.weekday())
    args: dict[str, Any] = {
        "block": "threshold",
        "cycle_week": (start - suggest.CYCLE_START).days // 7,
        "mode": "normal",
        "paused": False,
        "enabled": True,
        "held": False,
        "kinds": kinds(today),
        "equipment": (),
        "preferred": {},
        "moves": {},
        "history_days": suggest.HISTORY_DAYS,
    }
    args.update(more)
    return strength.week(activities or [], today, **args)["sessions"]


def by_slot(sessions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {s["slot"]: s for s in sessions}


def codes(session: dict[str, Any]) -> list[str]:
    return [r["code"] for r in session["reasons"]]


def placement(session: dict[str, Any]) -> list[str]:
    return [c for c in codes(session) if c in ("after_quality", "eve_of_quality")]


def on(today: date, *week: str) -> dict[date, str]:
    """The kinds of the days from `today` on, one per argument."""
    return {today + timedelta(days=i): k for i, k in enumerate(week)}


def days_of(sessions: list[dict[str, Any]]) -> dict[str, str]:
    return {s["slot"]: s["day"] for s in sessions}


def exercises(session: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return next(b["exercises"] for b in session["blocks"] if b["kind"] == kind)


def every_exercise(session: dict[str, Any]) -> list[dict[str, Any]]:
    """The exercises of a session in order, each followed by the one done in its rests if any."""
    out = []
    for b in session["blocks"]:
        for e in b["exercises"]:
            out += [e] if e["during_rest"] is None else [e, e["during_rest"]]
    return out


def combinations(lights: tuple[bool, ...] = (False, True)) -> Iterator[tuple[list[str], dict[str, Any]]]:
    for equipment in ALL_EQUIPMENT:
        for value in range(strength.STRENGTH_TOP + 1):
            for block in BLOCKS:
                for slot in strength.SLOTS:
                    for light in lights:
                        yield equipment, strength.content(slot, value, equipment, block, light)


# 6.1 The session counted


def test_a_session_counts_from_eight_minutes():
    assert strength.counted([lift(MONDAY, minutes=7.9)], MONDAY, 300) == []
    assert strength.counted([lift(MONDAY, minutes=8.0)], MONDAY, 300) == [MONDAY]


def test_crossfit_does_not_count():
    assert strength.counted([lift(MONDAY, sub_sport="crossfit")], MONDAY, 300) == []


def test_two_sessions_on_one_day_are_one():
    assert strength.counted([lift(MONDAY, 1), lift(MONDAY, 2, 30.0)], MONDAY + timedelta(days=1), 300) == [MONDAY]


def test_the_third_session_of_a_week_does_not_count():
    days = [MONDAY, MONDAY + timedelta(days=2), MONDAY + timedelta(days=4)]
    sessions = [lift(d, i) for i, d in enumerate(days)]
    assert strength.counted(sessions, MONDAY + timedelta(days=6), 300) == days[:2]
    later = MONDAY + timedelta(days=7)
    assert strength.level(strength.counted(sessions, later, 300), later) == (2, False)


def test_a_session_out_of_the_window_or_after_today_does_not_count():
    assert strength.counted([lift(MONDAY - timedelta(days=301))], MONDAY, 300) == []
    assert strength.counted([lift(MONDAY - timedelta(days=300))], MONDAY, 300) == [MONDAY - timedelta(days=300)]
    assert strength.counted([lift(MONDAY + timedelta(days=1))], MONDAY, 300) == []


def test_a_session_done_on_thursday_is_the_first_of_the_week_though_offered_on_tuesday():
    tuesday, thursday, friday = (MONDAY + timedelta(days=i) for i in (1, 3, 4))
    assert by_slot(plan(MONDAY))["a"]["day"] == tuesday.isoformat()
    first, second = plan(friday, [lift(thursday)])
    assert (first["slot"], first["is_done"], first["day"]) == ("a", True, thursday.isoformat())
    assert (second["slot"], second["is_done"]) == ("b", False)


# 6.2 The level


def test_the_level_after_some_sessions():
    end = MONDAY - timedelta(days=1)
    for n, expected in ((0, 0), (5, 5), (6, 6), (13, 13), (14, 14), (20, 14)):
        assert strength.level([a.day for a in history(n, end)][::-1], MONDAY) == (expected, False), n


def test_more_than_four_weeks_off_brings_the_level_down_to_four():
    for gap, expected in ((29, (4, True)), (28, (14, False))):
        last = MONDAY - timedelta(days=gap)
        sessions = sorted(a.day for a in history(14, last))
        assert strength.level(sessions, MONDAY) == expected, gap


def test_a_gap_between_two_sessions_brings_the_level_down_too():
    last = MONDAY - timedelta(days=31)
    sessions = [*sorted(a.day for a in history(14, last)), MONDAY - timedelta(days=2)]
    assert strength.level(sessions, MONDAY) == (5, True)


def test_a_return_says_how_many_sessions_are_left():
    sessions = history(14, MONDAY - timedelta(days=29))
    first, second = plan(MONDAY, sessions)
    assert first["reasons"][-1] == {"code": "return", "left": 2}
    assert second["reasons"][-1] == {"code": "return", "left": 1}
    assert plan(MONDAY)[0]["reasons"][-1] == {"code": "lead_in", "left": 6}


def test_the_second_session_of_the_week_does_not_depend_on_the_first_being_done():
    sessions = history(4, MONDAY - timedelta(days=1))
    wednesday = MONDAY + timedelta(days=2)
    undone = by_slot(plan(wednesday, sessions))["b"]
    done = by_slot(plan(wednesday, [*sessions, lift(MONDAY, 1)]))["b"]
    assert done["stage"] == undone["stage"] == "lead_in"
    assert done["blocks"] == undone["blocks"]
    assert done["reasons"][-1] == undone["reasons"][-1] == {"code": "lead_in", "left": 1}


# 6.3 and 6.4 The equipment and the catalogue


def test_every_piece_of_equipment_changes_an_exercise():
    for code in strength.EQUIPMENT:
        for value in (0, 8):
            changed = [
                slot
                for slot in strength.SLOTS
                if strength.content(slot, value, [code], "threshold", False)["blocks"]
                != strength.content(slot, value, [], "threshold", False)["blocks"]
            ]
            assert changed, (code, value)


def lifted(slot: str, equipment: list[str]) -> list[tuple[str, str]]:
    session = strength.content(slot, 8, equipment, "threshold", False)
    return [(e["code"], e["load"]) for e in exercises(session, "strength")]


def test_the_load_comes_from_the_first_piece_in_the_written_order():
    for equipment in (["barbell", "heavy_dumbbells", "kettlebell"], ["kettlebell", "heavy_dumbbells", "barbell"]):
        assert lifted("a", equipment) == [("bulgarian_split_squat", "heavy_dumbbells")]
        assert lifted("b", equipment) == [("deadlift", "barbell")]
    assert lifted("a", ["kettlebell"]) == [("bulgarian_split_squat", "kettlebell")]
    assert lifted("a", ["kettlebell", "dumbbells"]) == [("bulgarian_split_squat", "dumbbells")]
    assert lifted("a", ["kettlebell", "dumbbells", "bench"]) == [("bulgarian_split_squat", "dumbbells")]
    assert lifted("a", ["dumbbells"]) == [("bulgarian_split_squat", "dumbbells")]
    assert lifted("a", ["barbell", "kettlebell"]) == [("split_squat", "barbell")]
    assert lifted("a", ["barbell", "bench"]) == [("split_squat", "barbell")]
    assert lifted("a", []) == [("split_squat", "bodyweight")]
    for equipment, main in (
        (["kettlebell"], ("kettlebell_swing", "kettlebell")),
        (["kettlebell", "bench"], ("kettlebell_swing", "kettlebell")),
        (["kettlebell", "dumbbells"], ("kettlebell_swing", "kettlebell")),
        (["kettlebell", "barbell"], ("deadlift", "barbell")),
        (["kettlebell", "heavy_dumbbells"], ("deadlift", "heavy_dumbbells")),
        (["dumbbells"], ("deadlift", "dumbbells")),
        ([], ("single_leg_hip_raise", "bodyweight")),
    ):
        assert lifted("b", equipment) == [main], equipment
    calves = ((["kettlebell", "dumbbells", "barbell"], "dumbbells"), (["barbell", "kettlebell"], "kettlebell"))
    for equipment, load in calves:
        (main,) = exercises(strength.content("a", 8, equipment, "threshold", False), "strength")
        assert main["during_rest"]["load"] == load, equipment


def test_only_a_barbell_or_heavy_dumbbells_make_a_session_heavy():
    for equipment in ALL_EQUIPMENT:
        for slot in strength.SLOTS:
            heavy = strength.content(slot, 8, equipment, "threshold", False)["is_heavy"]
            assert heavy == bool({"barbell", "heavy_dumbbells"} & set(equipment)), (slot, equipment)


def test_every_garmin_pair_is_in_the_catalogue():
    catalogue = {(e["category"], e["exercise"]) for e in EXERCISES}
    assert set(strength.GARMIN.values()) - catalogue == set()
    assert set(strength.GARMIN_ON_BENCH.values()) - catalogue == set()
    missing = {
        (e["code"], e["load"])
        for equipment, session in combinations()
        for e in every_exercise(session)
        if strength.garmin_pair(e, equipment) not in catalogue
    }
    assert missing == set()


# The pair each exercise a session can send and the French label Garmin Connect gives it, read on 2026-12-12 in
# its public translations (`exercise_types_fr.properties`). It is the label of Garmin Connect, close to the one the
# watch shows without being the same. Keyed by what picks the pair: the code, the load and, for
# `single_leg_hip_raise` alone, whether a bench is declared. Not covered: the exact text of the watch; the other
# languages; the exercises no session sends.
GARMIN_LABELS = {
    ("jump_rope", "bodyweight", False): (("CARDIO", "JUMP_ROPE"), "Corde à sauter"),
    ("jump_squat", "bodyweight", False): (("PLYO", "BODY_WEIGHT_JUMP_SQUAT"), "Squat sauté"),
    ("lateral_leap_and_hop", "bodyweight", False): (("PLYO", "LATERAL_LEAP_AND_HOP"), "Saut latéral à cloche-pied"),
    ("jump_lunge", "bodyweight", False): (("PLYO", "ALTERNATING_JUMP_LUNGE"), "Fente sautée alternée"),
    ("bulgarian_split_squat", "dumbbells", False): (
        ("LUNGE", "DUMBBELL_BULGARIAN_SPLIT_SQUAT"),
        "Squat en fente bulgare avec haltères",
    ),
    ("bulgarian_split_squat", "heavy_dumbbells", False): (
        ("LUNGE", "DUMBBELL_BULGARIAN_SPLIT_SQUAT"),
        "Squat en fente bulgare avec haltères",
    ),
    ("bulgarian_split_squat", "kettlebell", False): (
        ("LUNGE", "DUMBBELL_BULGARIAN_SPLIT_SQUAT"),
        "Squat en fente bulgare avec haltères",
    ),
    ("split_squat", "barbell", False): (("LUNGE", "BARBELL_SPLIT_SQUAT"), "Squat en fente avec barre à disques"),
    ("split_squat", "bodyweight", False): (("LUNGE", "LUNGE"), "Fente"),
    ("deadlift", "barbell", False): (("DEADLIFT", "BARBELL_DEADLIFT"), "Soulevé de terre avec barre"),
    ("deadlift", "heavy_dumbbells", False): (("DEADLIFT", "DUMBBELL_DEADLIFT"), "Soulevé de terre"),
    ("deadlift", "dumbbells", False): (("DEADLIFT", "DUMBBELL_DEADLIFT"), "Soulevé de terre"),
    ("kettlebell_swing", "kettlebell", False): (("HIP_RAISE", "KETTLEBELL_SWING"), "Kettlebell Swing"),
    ("single_leg_hip_raise", "bodyweight", False): (
        ("HIP_RAISE", "SINGLE_LEG_HIP_RAISE"),
        "Extension de hanche sur une jambe",
    ),
    ("single_leg_hip_raise", "bodyweight", True): (
        ("HIP_RAISE", "SINGLE_LEG_HIP_RAISE_WITH_FOOT_ON_BENCH"),
        "Extension de hanche sur une jambe avec pied sur banc",
    ),
    ("single_leg_calf_raise", "bodyweight", False): (
        ("CALF_RAISE", "SINGLE_LEG_STANDING_CALF_RAISE"),
        "Extension des mollets sur une jambe",
    ),
    ("single_leg_calf_raise", "dumbbells", False): (
        ("CALF_RAISE", "SINGLE_LEG_STANDING_DUMBBELL_CALF_RAISE"),
        "Lever de mollet debout sur une jambe avec haltère",
    ),
    ("single_leg_calf_raise", "heavy_dumbbells", False): (
        ("CALF_RAISE", "SINGLE_LEG_STANDING_DUMBBELL_CALF_RAISE"),
        "Lever de mollet debout sur une jambe avec haltère",
    ),
    ("single_leg_calf_raise", "kettlebell", False): (
        ("CALF_RAISE", "SINGLE_LEG_STANDING_DUMBBELL_CALF_RAISE"),
        "Lever de mollet debout sur une jambe avec haltère",
    ),
    ("side_plank", "bodyweight", False): (("PLANK", "SIDE_PLANK"), "Planche latérale"),
    ("side_plank_feet_on_bench", "bodyweight", False): (
        ("PLANK", "SIDE_PLANK_WITH_FEET_ON_BENCH"),
        "Planche latérale avec pieds sur le banc",
    ),
    ("dead_bug", "bodyweight", False): (("HIP_STABILITY", "DEAD_BUG"), "Dead Bug"),
    ("hanging_knee_raise", "bodyweight", False): (("LEG_RAISE", "HANGING_LEG_RAISE"), "Relevé de jambes en suspension"),
    ("swiss_ball_rollout", "bodyweight", False): (("CORE", "SWISS_BALL_ROLLOUT"), "Roulé avec ballon d'exercice"),
    ("mountain_climber", "bodyweight", False): (("PLANK", "MOUNTAIN_CLIMBER"), "Position grimpeur"),
}


def test_every_pair_a_session_sends_has_had_its_garmin_label_read():
    wrong: dict[tuple[str, str, bool], tuple[str, str]] = {}
    for equipment, session in combinations():
        for e in every_exercise(session):
            key = (e["code"], e["load"], e["code"] == "single_leg_hip_raise" and "bench" in equipment)
            sent = strength.garmin_pair(e, equipment)
            read = GARMIN_LABELS.get(key)
            if read is None or read[0] != sent:
                wrong[key] = sent
    assert wrong == {}, f"read the Garmin label of the pair these exercises send before sending it: {wrong}"


def test_a_code_no_session_gives_any_more_still_resolves_so_a_kept_session_reads_back():
    assert "quadruped_leg_lift" in get_args(schema.StrengthExerciseCode)
    item = strength.exercise("quadruped_leg_lift", "bodyweight", 1, reps=8)
    assert strength.garmin_pair(item, []) == ("HIP_STABILITY", "QUADRUPED_WITH_LEG_LIFT")


def test_the_hip_raise_on_a_bench_is_the_catalogue_exercise_with_the_foot_on_it():
    (item,) = exercises(strength.content("b", 8, ["bench"], "threshold", False), "strength")
    assert strength.garmin_pair(item, ["bench"]) == ("HIP_RAISE", "SINGLE_LEG_HIP_RAISE_WITH_FOOT_ON_BENCH")
    assert strength.garmin_pair(item, []) == ("HIP_RAISE", "SINGLE_LEG_HIP_RAISE")


# 6.5 The session


def dose(value: int, equipment: list[str], light: bool = False, slot: str = "a") -> dict[str, Any]:
    session = strength.content(slot, value, equipment, "threshold", light)
    (main,) = exercises(session, "strength")
    calf = main["during_rest"]
    return {
        "main": (main["sets"], main["reps"], main["reserve"], main["rest_seconds"]),
        "calf": (calf["sets"], calf["reps"], calf["hold_seconds"], calf["rest_seconds"]),
        "contacts": sum(e["sets"] * e["reps"] for e in exercises(session, "plyometric")),
        "stage": session["stage"],
    }


def test_the_dose_of_each_level():
    loaded = ["barbell", "dumbbells"]
    rows = {
        (0, 1): ((2, 12, 4, 90), (2, 12, 3, 30), 30, "lead_in"),
        (2, 3): ((3, 10, 3, 90), (2, 10, 3, 30), 40, "lead_in"),
        (4, 5): ((3, 8, 3, 120), (2, 8, 3, 30), 50, "lead_in"),
        (6, 13): ((3, 6, 2, 150), (3, 8, 3, 50), 50, "heavy"),
        (14, 14): ((4, 5, 2, 150), (3, 6, 3, 70), 50, "heavy"),
    }
    for levels, (main, calf, contacts, stage) in rows.items():
        for value in levels:
            assert dose(value, loaded) == {"main": main, "calf": calf, "contacts": contacts, "stage": stage}, value
            for equipment in (["dumbbells"], []):
                assert dose(value, equipment)["contacts"] == contacts, (value, equipment)


def test_without_a_heavy_load_the_heavy_stage_lifts_more_reps_and_jumps_the_same():
    for value in (6, 14):
        got = dose(value, ["dumbbells"])
        assert got["main"] == (3, 10, 2, 90)
        assert got["contacts"] == 50
    assert dose(4, ["dumbbells"])["main"] == (3, 8, 3, 120), "the lead-in keeps its dose"


@pytest.mark.parametrize("equipment", [["kettlebell"], ["kettlebell", "dumbbells"]])
def test_the_kettlebell_swing_has_its_own_dose_with_no_reserve_and_the_calves_in_its_rests(equipment):
    def swing(value: int, light: bool = False) -> dict[str, Any]:
        (main,) = exercises(strength.content("b", value, equipment, "threshold", light), "strength")
        assert main["code"] == "kettlebell_swing"
        return main

    for value, sets, reps, seconds in (
        (0, 3, 10, 20),
        (1, 3, 10, 20),
        (2, 4, 15, 30),
        (5, 4, 15, 30),
        (6, 6, 15, 30),
        (14, 6, 15, 30),
    ):
        main = swing(value)
        assert (main["sets"], main["reps"], main["seconds"]) == (sets, reps, seconds), value
        assert (main["rest_seconds"], main["reserve"], main["is_per_side"]) == (30, None, False), value
        calf = main["during_rest"]
        assert calf["code"] == "single_leg_calf_raise", value
        assert calf["sets"] <= main["sets"], value
        assert calf["rest_seconds"] == strength.REST_AFTER_CALF_S, value
    for value, sets in ((0, 2), (2, 3), (6, 5), (14, 5)):
        assert swing(value, light=True)["sets"] == sets, value


def test_a_calf_raise_without_a_load_is_two_sets_of_fifteen_at_every_level():
    for value in range(strength.STRENGTH_TOP + 1):
        assert dose(value, ["barbell"])["calf"] == (2, 15, 3, 30)


def test_a_lighter_week_takes_a_set_off_both_sessions_and_says_why():
    normal = by_slot(plan(MONDAY, heavy_history(), equipment=["barbell"]))
    light = by_slot(plan(MONDAY, heavy_history(), equipment=["barbell"], mode="light"))
    for slot in strength.SLOTS:
        assert light[slot]["is_light"] and not normal[slot]["is_light"]
        assert (exercises(normal[slot], "strength")[0]["sets"], exercises(light[slot], "strength")[0]["sets"]) == (3, 2)
        assert {"code": "light_week", "left": None} in light[slot]["reasons"]
        assert "light_week" not in codes(normal[slot])


def test_the_heavy_stage_without_a_heavy_load_says_so():
    for equipment, said in (
        (["dumbbells"], True),
        ([], True),
        (["dumbbells", "heavy_dumbbells"], False),
        (["barbell"], False),
    ):
        for session in plan(MONDAY, heavy_history(), equipment=equipment):
            assert ({"code": "no_heavy_load", "left": None} in session["reasons"]) == said, equipment
    assert all("no_heavy_load" not in codes(s) for s in plan(MONDAY, equipment=["dumbbells"])), "lead-in"


def test_a_lighter_week_takes_a_set_off_and_cuts_the_jumps():
    loaded = ["barbell", "dumbbells"]
    assert dose(8, loaded, light=True) == {
        "main": (2, 6, 2, 150),
        "calf": (2, 8, 3, 50),
        "contacts": 30,
        "stage": "heavy",
    }
    assert dose(14, loaded, light=True)["main"] == (3, 5, 2, 150)
    assert dose(0, loaded, light=True)["main"] == (2, 12, 4, 90), "never under two sets"
    assert dose(0, loaded, light=True)["contacts"] == 20
    assert dose(2, loaded, light=True)["contacts"] == 20, "a set of each jump at least"
    assert dose(8, ["dumbbells"], light=True)["contacts"] == 30
    assert strength.content("a", 8, loaded, "threshold", True)["is_light"]


def test_the_jumps_follow_the_lead_in_then_the_block():
    def jumps(value: int, block: str) -> list[str]:
        return [e["code"] for e in exercises(strength.content("a", value, [], block, False), "plyometric")]

    assert jumps(1, "hills") == ["jump_squat"]
    assert jumps(5, "hills") == ["jump_squat", "lateral_leap_and_hop"]
    assert jumps(6, "threshold") == ["jump_squat", "lateral_leap_and_hop"]
    assert jumps(6, "vo2max") == ["jump_squat", "jump_lunge"]
    assert jumps(6, "hills") == ["jump_lunge", "lateral_leap_and_hop"]


def test_a_session_holds_the_jumps_one_heavy_exercise_and_the_core_after_the_rope_if_any():
    for equipment, session in combinations():
        kinds = [b["kind"] for b in session["blocks"]]
        rope = "jump_rope" in equipment
        assert kinds == ["warmup"] * rope + ["plyometric", "strength", "core"], equipment
        assert len(exercises(session, "strength")) == 1
        if rope:
            (warmup,) = exercises(session, "warmup")
            assert (warmup["code"], warmup["sets"], warmup["seconds"], warmup["reps"]) == ("jump_rope", 1, 60, None)


def test_the_calves_are_done_in_the_rests_of_the_heavy_exercise_and_of_no_other():
    for equipment, session in combinations():
        (main,) = exercises(session, "strength")
        calf = main["during_rest"]
        assert (calf["code"], calf["is_per_side"], calf["during_rest"]) == ("single_leg_calf_raise", True, None)
        assert calf["sets"] <= main["sets"], equipment
        others = [e for b in session["blocks"] if b["kind"] != "strength" for e in b["exercises"]]
        assert all(e["during_rest"] is None for e in others), equipment


def test_the_calves_keep_their_sets_in_the_first_rests_of_a_heavy_exercise_with_more():
    for value, equipment, light, sets in (
        (14, ["barbell", "dumbbells"], False, (4, 3)),
        (8, ["barbell"], False, (3, 2)),
        (14, ["barbell"], True, (3, 2)),
        (6, ["dumbbells"], False, (3, 3)),
        (8, ["barbell", "dumbbells"], True, (2, 2)),
    ):
        (main,) = exercises(strength.content("a", value, equipment, "threshold", light), "strength")
        assert (main["sets"], main["during_rest"]["sets"]) == sets, (value, equipment, light)


def test_what_is_left_of_a_rest_after_the_calves_is_never_under_30_seconds():
    def left(value: int, equipment: list[str]) -> tuple[int, int]:
        (main,) = exercises(strength.content("a", value, equipment, "threshold", False), "strength")
        return main["rest_seconds"], main["during_rest"]["rest_seconds"]

    assert left(14, ["heavy_dumbbells"]) == (150, 70)  # 150 s - 15 s to set up - 2 x 30 s - 5 s to change hands
    assert left(4, ["dumbbells"]) == (120, 30)  # 120 s - 15 s - 2 x 40 s - 5 s leaves 20 s
    assert left(14, ["barbell"]) == (150, 30)  # 2 x 75 s on body weight fill the whole rest


def test_a_session_a_lasts_15_minutes_at_the_start_without_equipment_and_19_at_the_top_with_a_barbell():
    assert strength.content("a", 0, [], "threshold", False)["minutes"] == 15
    assert strength.content("a", 14, ["barbell"], "threshold", False)["minutes"] == 19


def test_a_normal_week_jumps_30_to_50_contacts_in_sets_of_ten_with_30_s_of_rest():
    for equipment, session in combinations((False,)):
        jumps = exercises(session, "plyometric")
        assert 30 <= sum(e["sets"] * e["reps"] for e in jumps) <= 50, equipment
        assert {(e["reps"], e["seconds"], e["rest_seconds"]) for e in jumps} == {(10, 20, 30)}, equipment


def test_the_session_ends_on_one_set_of_side_plank_then_one_set_of_the_trunk_exercise():
    for equipment in ALL_EQUIPMENT:
        trunk_a = ("hanging_knee_raise", 1, 8, False) if "pull_up_bar" in equipment else ("dead_bug", 1, 8, True)
        if "gym_ball" in equipment:
            trunk_b = ("swiss_ball_rollout", 1, 8, False)
        else:
            trunk_b = ("mountain_climber", 1, None, False)
        expected = {
            "a": ("side_plank", trunk_a),
            "b": ("side_plank_feet_on_bench" if "bench" in equipment else "side_plank", trunk_b),
        }
        for slot in strength.SLOTS:
            for value in range(strength.STRENGTH_TOP + 1):
                for block in BLOCKS:
                    for light in (False, True):
                        session = strength.content(slot, value, equipment, block, light)
                        assert session["blocks"][-1]["kind"] == "core"
                        plank, trunk = exercises(session, "core")
                        got = (plank["code"], (trunk["code"], trunk["sets"], trunk["reps"], trunk["is_per_side"]))
                        assert got == expected[slot], (slot, block, equipment)
                        assert (plank["sets"], plank["seconds"], plank["is_per_side"]) == (1, 30, True), equipment
                        if trunk["code"] == "mountain_climber":
                            assert trunk["seconds"] == 30, equipment


def test_every_exercise_has_a_duration_and_reps_unless_it_is_held():
    untimed = {e["code"] for _, session in combinations() for e in every_exercise(session) if e["seconds"] is None}
    held = {e["code"] for _, session in combinations() for e in every_exercise(session) if e["reps"] is None}
    assert untimed == set()
    assert held <= {"side_plank", "side_plank_feet_on_bench", "mountain_climber", "jump_rope"}


def test_every_exercise_of_the_week_has_a_duration():
    sessions = plan(MONDAY, heavy_history(), equipment=("barbell", "dumbbells", "jump_rope", "bands"))

    assert sessions
    assert [e["code"] for s in sessions for e in every_exercise(s) if e["seconds"] is None] == []


def test_a_set_lasts_its_reps_at_their_tempo_rounded_up_to_five_seconds():
    session = strength.content("a", 8, ["heavy_dumbbells"], "threshold", False)
    (main,) = exercises(session, "strength")
    calf = main["during_rest"]
    jump = exercises(session, "plyometric")[0]
    plank, trunk = exercises(session, "core")

    assert (main["reps"], main["seconds"]) == (6, 25)  # 6 x 4 s = 24 s
    assert (calf["reps"], calf["seconds"]) == (8, 40)  # 8 x 5 s, the hold included
    assert (jump["reps"], jump["seconds"]) == (10, 20)  # 10 contacts x 2 s
    assert (trunk["reps"], trunk["seconds"]) == (8, 35)  # 8 x 4 s = 32 s
    assert (plank["reps"], plank["seconds"]) == (None, 30)


# 6.6 The order of the week and the day given


def test_the_order_of_the_sessions_turns_from_week_to_week():
    assert [s["slot"] for s in plan(MONDAY)] == ["a", "b"]
    assert [s["slot"] for s in plan(MONDAY, cycle_week=EVEN + 1)] == ["b", "a"]
    assert [s["slot"] for s in plan(MONDAY + timedelta(days=7))] == ["b", "a"]


def test_a_move_to_the_eve_of_a_quality_run_is_kept():
    thursday = MONDAY + timedelta(days=3)
    a = by_slot(plan(MONDAY, heavy_history(), moves={"strength_a": thursday}))["a"]
    assert a["day"] == thursday.isoformat()
    assert a["reasons"][0] == {"code": "moved", "left": None}


def test_a_move_outside_the_days_left_is_not_read():
    a = by_slot(plan(MONDAY, heavy_history(), moves={"strength_a": MONDAY + timedelta(days=7)}))["a"]
    assert a["day"] == (MONDAY + timedelta(days=1)).isoformat()


def test_a_preferred_day_is_kept_and_a_past_one_leaves_the_default():
    thursday = MONDAY + timedelta(days=3)
    a = by_slot(plan(MONDAY, heavy_history(), preferred={"a": 3}))["a"]
    assert (a["day"], a["reasons"][0]["code"]) == (thursday.isoformat(), "preferred")
    wednesday = MONDAY + timedelta(days=2)
    a = by_slot(plan(wednesday, heavy_history(), preferred={"a": 0}))["a"]
    assert a["day"] == wednesday.isoformat()
    assert "preferred" not in [r["code"] for r in a["reasons"]]


def test_with_quality_runs_on_tuesday_and_friday_a_goes_after_one_and_b_after_the_other():
    for activities in ([], heavy_history()):
        sessions = by_slot(plan(MONDAY, activities))
        assert sessions["a"]["day"] == (MONDAY + timedelta(days=1)).isoformat()
        assert sessions["b"]["day"] == (MONDAY + timedelta(days=4)).isoformat()
        assert sessions["a"]["reasons"][0] == {"code": "after_quality", "left": None}


def test_a_session_not_done_slides_to_today_and_the_other_stays():
    wednesday = MONDAY + timedelta(days=2)
    sessions = by_slot(plan(wednesday, heavy_history()))
    assert sessions["a"]["day"] == wednesday.isoformat()
    assert sessions["b"]["day"] == (MONDAY + timedelta(days=4)).isoformat()
    assert not sessions["a"]["is_done"]


def test_the_lead_in_keeps_away_from_the_days_before_a_quality_run_or_the_long_run():
    days = {date.fromisoformat(s["day"]).weekday() for s in plan(MONDAY)}
    assert days.isdisjoint({0, 2, 3, 5})
    days = {date.fromisoformat(s["day"]).weekday() for s in plan(MONDAY + timedelta(days=2))}
    assert days.isdisjoint({2, 3, 5})


def test_a_day_held_back_this_morning_does_not_take_a_session_while_another_is_free():
    tuesday = MONDAY + timedelta(days=1)
    days = [s["day"] for s in plan(tuesday, heavy_history(), held=True)]
    assert tuesday.isoformat() not in days
    assert tuesday.isoformat() in [s["day"] for s in plan(tuesday, heavy_history())]


def test_a_pause_day_is_not_given_a_session():
    week = ("easy", "pause", "easy", "easy", "pause", "easy", "long")
    days = {date.fromisoformat(s["day"]).weekday() for s in plan(MONDAY, heavy_history(), kinds=kinds(MONDAY, week))}
    assert days.isdisjoint({1, 4})


def test_on_sunday_two_sessions_left_show_as_one():
    sunday = MONDAY + timedelta(days=6)
    sessions = plan(sunday, heavy_history())
    assert [(s["slot"], s["day"]) for s in sessions] == [("a", sunday.isoformat())]


def test_a_pause_empties_the_week():
    assert plan(MONDAY, heavy_history(), paused=True) == []


def test_strength_switched_off_empties_the_week_whatever_the_day_picked_or_the_move():
    args = {"preferred": {"a": 3}, "moves": {"strength_b": MONDAY + timedelta(days=5)}}
    assert len(plan(MONDAY, heavy_history(), **args)) == 2
    assert plan(MONDAY, heavy_history(), enabled=False, **args) == []


def test_the_same_morning_gives_the_same_week():
    args = {"moves": {"strength_b": MONDAY + timedelta(days=5)}, "equipment": ["bands", "dumbbells"]}
    assert plan(MONDAY, heavy_history(), **args) == plan(MONDAY, heavy_history(), **args)


def test_the_eve_of_a_quality_run_is_given_when_no_other_day_is_left_and_says_so():
    thursday = MONDAY + timedelta(days=3)
    saturday = thursday + timedelta(days=2)
    week = on(thursday, "easy", "quality", "easy", "pause")
    sessions = by_slot(plan(thursday, heavy_history(), kinds=week, moves={"strength_b": saturday}))
    assert sessions["a"]["day"] == thursday.isoformat()
    assert sessions["a"]["reasons"][0] == {"code": "eve_of_quality", "left": None}
    assert sessions["b"]["day"] == saturday.isoformat()


def test_a_day_avoided_for_another_reason_than_a_quality_run_the_next_day_gives_no_placement_reason():
    saturday = MONDAY + timedelta(days=5)
    (held,) = plan(saturday, heavy_history(), kinds=on(saturday, "easy", "pause"), held=True)
    assert (held["day"], placement(held)) == (saturday.isoformat(), [])
    thursday = MONDAY + timedelta(days=3)
    week = on(thursday, "easy", "long", "easy", "pause")
    eve_of_long = by_slot(plan(thursday, kinds=week, moves={"strength_b": thursday + timedelta(days=2)}))
    assert (eve_of_long["a"]["day"], placement(eve_of_long["a"])) == (thursday.isoformat(), [])
    friday = MONDAY + timedelta(days=4)
    two_days_before = by_slot(plan(friday, kinds=on(friday, "easy", "easy", "quality")))
    assert (two_days_before["a"]["day"], placement(two_days_before["a"])) == (friday.isoformat(), [])
    assert placement(two_days_before["b"]) == ["after_quality"]


def test_two_days_of_the_same_rank_go_to_the_one_away_from_the_other_sessions():
    sessions = plan(MONDAY, heavy_history(), kinds=on(MONDAY, *["easy"] * 7))
    assert days_of(sessions) == {
        "a": (MONDAY + timedelta(days=1)).isoformat(),
        "b": (MONDAY + timedelta(days=3)).isoformat(),
    }
    assert [placement(s) for s in sessions] == [[], []]


def test_a_preferred_day_that_is_today_is_kept():
    wednesday = MONDAY + timedelta(days=2)
    sessions = by_slot(plan(wednesday, heavy_history(), preferred={"b": 2}))
    assert (sessions["b"]["day"], sessions["b"]["reasons"][0]["code"]) == (wednesday.isoformat(), "preferred")
    assert sessions["a"]["day"] == (MONDAY + timedelta(days=4)).isoformat()


def test_a_rest_day_is_placed_as_an_easy_day():
    done = [*heavy_history(), lift(MONDAY, 1)]
    wednesday = MONDAY + timedelta(days=2)
    friday = (MONDAY + timedelta(days=4)).isoformat()
    for today_kind in ("rest", "easy"):
        (b,) = plan(wednesday, done, kinds=on(wednesday, today_kind, "easy", "quality", "easy", "long"))[1:]
        assert b["day"] == friday, today_kind
    saturday = MONDAY + timedelta(days=5)
    (b,) = plan(saturday, done, kinds=on(saturday, "long", "rest"))[1:]
    assert b["day"] == (saturday + timedelta(days=1)).isoformat()


def test_a_race_day_is_never_given_and_its_eve_is_avoided():
    wednesday = MONDAY + timedelta(days=2)
    week = on(wednesday, "easy", "easy", "easy", "easy", "race")
    for activities in ([], heavy_history()):
        sessions = plan(wednesday, activities, kinds=week)
        assert days_of(sessions) == {"a": wednesday.isoformat(), "b": (wednesday + timedelta(days=2)).isoformat()}
    saturday = MONDAY + timedelta(days=5)
    (only,) = plan(saturday, heavy_history(), kinds=on(saturday, "easy", "race"))
    assert (only["day"], placement(only)) == (saturday.isoformat(), [])
    sunday = saturday + timedelta(days=1)
    kept = by_slot(plan(saturday, heavy_history(), kinds=on(saturday, "easy", "race"), preferred={"b": 6}))
    assert (kept["b"]["day"], kept["b"]["reasons"][0]["code"]) == (sunday.isoformat(), "preferred")
    assert set(kept) == {"b"}, "the only other day left is its neighbour"
    moved = by_slot(plan(saturday, heavy_history(), kinds=on(saturday, "easy", "race"), moves={"strength_a": sunday}))
    assert (moved["a"]["day"], moved["a"]["reasons"][0]["code"]) == (sunday.isoformat(), "moved")
    assert set(moved) == {"a"}


def test_a_preferred_day_that_already_holds_a_session_done_leaves_the_next_one_to_the_default():
    thursday = MONDAY + timedelta(days=3)
    done = [*heavy_history(), lift(thursday, 1)]
    saturday = (thursday + timedelta(days=2)).isoformat()
    sessions = by_slot(plan(thursday, done, preferred={"b": 3}))
    assert (sessions["a"]["is_done"], sessions["a"]["day"]) == (True, thursday.isoformat())
    assert sessions["b"]["day"] == saturday
    assert "preferred" not in codes(sessions["b"])
    moved = by_slot(plan(thursday, done, preferred={"b": 3}, moves={"strength_b": thursday}))
    assert moved["b"]["day"] == saturday
    assert "moved" not in codes(moved["b"])


def test_a_preferred_day_free_of_any_session_done_is_kept_once_another_session_is_done():
    tuesday, wednesday, friday = (MONDAY + timedelta(days=i) for i in (1, 2, 4))
    done = [*heavy_history(), lift(tuesday, 1)]
    sessions = by_slot(plan(wednesday, done, kinds=on(wednesday, *["easy"] * 5), preferred={"b": 4}))
    assert (sessions["a"]["is_done"], sessions["a"]["day"]) == (True, tuesday.isoformat())
    assert (sessions["b"]["day"], sessions["b"]["reasons"][0]["code"]) == (friday.isoformat(), "preferred")


# No two strength sessions on one day or on two days running

DECEMBER = date(2026, 12, 7)  # the Monday of an odd week: b comes first
SEASONED = history(10, date(2026, 11, 26))  # the heavy stage, last session on a Thursday
KINDS = ("easy", "quality", "long", "rest", "pause", "race")


def day(offset: int) -> date:
    return DECEMBER + timedelta(days=offset)


def isos(*offsets: int) -> list[str]:
    return [day(k).isoformat() for k in offsets]


def to_come(sessions: list[dict[str, Any]]) -> list[str]:
    return sorted(s["day"] for s in sessions if not s["is_done"])


def test_a_friday_before_a_quality_run_on_saturday_gives_saturday_alone():
    week = ("easy", "quality", "easy", "easy", "easy", "quality", "long")
    sessions = plan(day(4), SEASONED, kinds=kinds(day(4), week))
    assert to_come(sessions) == isos(5)
    assert [s["move_days"] for s in sessions] == [isos(4, 5, 6)]


def test_a_saturday_before_the_long_run_gives_saturday_alone():
    week = ("easy", "quality", "easy", "rest", "easy", "easy", "long")
    assert to_come(plan(day(5), SEASONED, kinds=kinds(day(5), week))) == isos(5)


def test_the_day_after_a_session_done_is_not_given():
    week = ("easy", "easy", "quality", "easy", "easy", "easy", "long")
    sessions = by_slot(plan(day(2), [*SEASONED, lift(day(1), 1)], kinds=kinds(day(2), week)))
    assert (sessions["b"]["is_done"], sessions["b"]["move_days"]) == (True, [])
    assert sessions["a"]["day"] == day(3).isoformat()
    assert sessions["a"]["move_days"] == isos(3, 4, 5, 6)


def test_a_session_done_on_sunday_keeps_monday_free():
    week = ("quality", "easy", "easy", "quality", "easy", "easy", "long")
    sessions = plan(DECEMBER, history(10, day(-1)), kinds=kinds(DECEMBER, week))
    assert to_come(sessions) == isos(1, 3)
    assert [s["move_days"] for s in sessions] == [isos(1, 2, 3, 4, 5, 6)] * 2


def test_on_sunday_the_session_left_after_one_done_on_saturday_is_not_given():
    sunday, saturday = day(-1), day(-2)
    sessions = plan(sunday, [*SEASONED, lift(saturday, 1)], kinds=on(sunday, "long"))
    assert [(s["slot"], s["is_done"], s["day"]) for s in sessions] == [("a", True, saturday.isoformat())]


def test_a_third_session_of_the_week_done_on_sunday_keeps_monday_free():
    week = ("quality", "easy", "easy", "quality", "easy", "easy", "long")
    two = [*SEASONED, lift(date(2026, 12, 1), 1), lift(date(2026, 12, 3), 2)]
    assert DECEMBER.isoformat() in to_come(plan(DECEMBER, two, kinds=kinds(DECEMBER, week)))
    sessions = plan(DECEMBER, [*two, lift(day(-1), 3)], kinds=kinds(DECEMBER, week))
    assert to_come(sessions) == isos(1, 3)
    assert [s["move_days"] for s in sessions] == [isos(1, 2, 3, 4, 5, 6)] * 2


def test_a_strength_activity_that_does_not_count_keeps_no_day_free():
    week = ("quality", "easy", "easy", "quality", "easy", "easy", "long")
    for other in (lift(day(-1), 1, minutes=7.0), lift(day(-1), 1, sub_sport="crossfit")):
        sessions = plan(DECEMBER, [*SEASONED, other], kinds=kinds(DECEMBER, week))
        assert DECEMBER.isoformat() in to_come(sessions)
        assert [s["move_days"] for s in sessions] == [isos(0, 1, 2, 3, 4, 5, 6)] * 2
    counts = plan(DECEMBER, [*SEASONED, lift(day(-1), 1, minutes=8.0)], kinds=kinds(DECEMBER, week))
    assert DECEMBER.isoformat() not in to_come(counts)


def test_a_move_next_to_a_session_done_is_not_kept_and_leaves_the_preferred_day_or_the_default():
    week = kinds(day(2), ("easy", "easy", "quality", "easy", "easy", "easy", "long"))
    done = [*SEASONED, lift(day(1), 1)]
    move = {"strength_a": day(2)}
    preferred = by_slot(plan(day(2), done, kinds=week, moves=move, preferred={"a": 4}))["a"]
    assert (preferred["day"], codes(preferred)[0]) == (day(4).isoformat(), "preferred")
    assert preferred["move_days"] == isos(3, 4, 5, 6)
    default = by_slot(plan(day(2), done, kinds=week, moves=move))["a"]
    assert default["day"] == day(3).isoformat()
    assert "moved" not in codes(default)
    kept = by_slot(plan(day(2), SEASONED, kinds=week, moves=move))["a"]
    assert (kept["day"], codes(kept)[0]) == (day(2).isoformat(), "moved")


def test_of_two_moves_next_to_each_other_the_first_of_the_week_is_kept():
    sessions = by_slot(plan(DECEMBER, SEASONED, moves={"strength_b": day(3), "strength_a": day(2)}))
    assert (sessions["b"]["day"], codes(sessions["b"])[0]) == (day(3).isoformat(), "moved")
    assert (sessions["a"]["day"], codes(sessions["a"])[0]) == (day(1).isoformat(), "after_quality")
    assert sessions["a"]["move_days"] == isos(0, 1, 5, 6)
    assert sessions["b"]["move_days"] == isos(0, 1, 2, 3, 4, 5, 6)


def test_a_move_next_to_the_preferred_day_of_the_other_session_is_kept_and_the_other_steps_aside():
    sessions = by_slot(plan(DECEMBER, SEASONED, moves={"strength_a": day(2)}, preferred={"b": 3}))
    assert (sessions["a"]["day"], codes(sessions["a"])[0]) == (day(2).isoformat(), "moved")
    assert (sessions["b"]["day"], codes(sessions["b"])[0]) == (day(4).isoformat(), "after_quality")
    assert sessions["a"]["move_days"] == isos(0, 1, 2, 3, 4, 5, 6)
    assert sessions["b"]["move_days"] == isos(0, 4, 5, 6)


def test_of_two_preferred_days_next_to_each_other_the_first_of_the_week_is_kept():
    sessions = by_slot(plan(DECEMBER, SEASONED, preferred={"b": 3, "a": 2}))
    assert (sessions["b"]["day"], codes(sessions["b"])[0]) == (day(3).isoformat(), "preferred")
    assert (sessions["a"]["day"], codes(sessions["a"])[0]) == (day(1).isoformat(), "after_quality")
    assert [s["move_days"] for s in sessions.values()] == [isos(0, 1, 2, 3, 4, 5, 6)] * 2


@settings(max_examples=500, deadline=None, derandomize=True, database=None)
@given(
    today=st.integers(0, 6),
    week=st.tuples(*[st.sampled_from(KINDS)] * 7),
    lifted=st.sets(st.integers(-1, 6)),
    moved=st.dictionaries(st.sampled_from(("strength_a", "strength_b")), st.integers(0, 6)),
    preferred=st.dictionaries(st.sampled_from(strength.SLOTS), st.integers(0, 6)),
    held=st.booleans(),
    seasoned=st.booleans(),
)
def test_no_session_to_come_is_a_neighbour_of_another_strength_session(
    today, week, lifted, moved, preferred, held, seasoned
):
    now = day(today)
    recorded = [day(k) for k in sorted(lifted) if k <= today]
    activities = [*(SEASONED if seasoned else []), *(lift(d, 1 + i) for i, d in enumerate(recorded))]
    moves = {role: day(k) for role, k in moved.items()}
    sessions = plan(now, activities, kinds=kinds(now, week), moves=moves, preferred=preferred, held=held)
    coming = [date.fromisoformat(d) for d in to_come(sessions)]
    for i, d in enumerate(coming):
        assert all(abs((d - other).days) >= 2 for other in [*recorded, *coming[i + 1 :]]), (d, recorded, coming)
    for s in sessions:
        assert (s["move_days"] == []) if s["is_done"] else (s["day"] in s["move_days"]), s


def test_the_status_hands_the_equipment_and_the_preferred_days_to_the_week():
    monday = histories.END
    runs = histories.until(histories.constant(race_days_ago=100), monday)
    body, _, _ = service.compute_status(
        runs,
        histories.health(monday),
        190.0,
        "profile",
        "male",
        monday,
        strength_equipment=["barbell"],
        strength_days={"b": 3},
    )
    sessions = by_slot(body["suggestion"]["strength"]["sessions"])
    assert (sessions["b"]["day"], codes(sessions["b"])[0]) == ((monday + timedelta(days=3)).isoformat(), "preferred")
    assert exercises(sessions["b"], "strength")[0]["load"] == "barbell"


def test_the_status_hands_strength_switched_off_to_the_week():
    monday = histories.END
    runs = histories.until(histories.constant(race_days_ago=100), monday)
    health = histories.health(monday)
    days = {"a": 1, "b": 3}

    on = service.compute_status(runs, health, 190.0, "profile", "male", monday, strength_days=days)[0]
    off = service.compute_status(
        runs, health, 190.0, "profile", "male", monday, strength_enabled=False, strength_days=days
    )[0]

    assert len(on["suggestion"]["strength"]["sessions"]) == 2
    assert off["suggestion"]["strength"] == {"sessions": []}
    assert off["suggestion"]["days"] == on["suggestion"]["days"]


def suggestion(**plan) -> dict[str, Any]:
    """The suggestion of the steady athlete on the Monday of `histories.END`, with a plan of the week."""
    monday = histories.END
    runs = histories.until(histories.constant(race_days_ago=100), monday)
    body, _, _ = service.compute_status(runs, histories.health(monday), 190.0, "profile", "male", monday, **plan)
    return body["suggestion"]


def run_days(out: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {d["day"]: d for d in out["days"]}


def keeps_away_from_a(out: dict[str, Any], moved: date) -> None:
    """Session a, moved to `moved`, may still be moved anywhere; the other session keeps off its neighbours."""
    sessions = by_slot(out["strength"]["sessions"])
    assert sessions["a"]["move_days"] == [(histories.END + timedelta(days=k)).isoformat() for k in range(7)]
    near = {(moved + timedelta(days=k)).isoformat() for k in (-1, 0, 1)}
    for other in (s for slot, s in sessions.items() if slot != "a"):
        assert other["day"] not in near
        assert near.isdisjoint(other["move_days"])


def test_the_status_keeps_a_strength_session_moved_to_the_eve_of_a_quality_run():
    usual = suggestion()
    quality = [date.fromisoformat(d["day"]) for d in usual["days"] if d["kind"] == "quality"]
    eve = next(d - timedelta(days=1) for d in quality if d > histories.END)
    assert by_slot(usual["strength"]["sessions"])["a"]["day"] != eve.isoformat()

    moved = suggestion(moves={"strength_a": eve})

    a = by_slot(moved["strength"]["sessions"])["a"]
    assert (a["day"], a["reasons"][0]) == (eve.isoformat(), {"code": "moved", "left": None})
    keeps_away_from_a(moved, eve)
    assert moved["days"] == usual["days"]


def test_the_status_keeps_a_strength_session_moved_to_a_day_the_run_plan_holds():
    wednesday = histories.END + timedelta(days=2)
    run_moved = suggestion(moves={"main": wednesday})
    held = run_days(run_moved)[wednesday.isoformat()]
    assert held["kind"] == "quality" and "moved" in codes(held)

    both = suggestion(moves={"main": wednesday, "strength_a": wednesday})

    a = by_slot(both["strength"]["sessions"])["a"]
    assert (a["day"], a["reasons"][0]["code"]) == (wednesday.isoformat(), "moved")
    keeps_away_from_a(both, wednesday)
    assert both["days"] == run_moved["days"]


def test_the_status_keeps_a_strength_session_moved_to_the_preferred_day_of_a_run_session():
    thursday = histories.END + timedelta(days=3)
    main_type = next(
        d["session"]["type"] for d in suggestion()["days"] if d["kind"] == "quality" and d["session"]["main"]
    )
    preferred = suggestion(preferred={main_type: 3})
    held = run_days(preferred)[thursday.isoformat()]
    assert held["kind"] == "quality" and "preferred_day" in codes(held)

    both = suggestion(preferred={main_type: 3}, moves={"strength_a": thursday})

    a = by_slot(both["strength"]["sessions"])["a"]
    assert (a["day"], a["reasons"][0]["code"]) == (thursday.isoformat(), "moved")
    keeps_away_from_a(both, thursday)
    assert both["days"] == preferred["days"]
