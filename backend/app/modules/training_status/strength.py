"""Strength sessions of the week: what each one holds, and the day it is given.

Two sessions a week, A (knee dominant) and B (hip dominant), alternating their order from week to week. The
level is replayed every morning from the sessions recorded; nothing is stored. Each exercise is one of the
Garmin Connect catalogue, so that a session can later be sent to the watch as it is.
"""

import math
from collections.abc import Collection, Iterable
from datetime import date, timedelta
from typing import Any

from .status import Activity

# Judgement: under the shortest session planned, 510 s (8 min 30 s), with half a minute to spare; that one is
# session B at level 14 in a lighter week, with dumbbells carrying the load and no gym ball.
STRENGTH_MINUTES = 8.0
WEEK_SESSIONS = 2  # judgement: the dose of the trials in runners
STRENGTH_TOP = 14  # judgement: seven weeks of two sessions to reach the last step of the table
STRENGTH_RESET_DAYS = 28  # judgement: past four weeks off the level comes down; trial gains last four or five weeks
LEAD_IN_SESSIONS = 6  # judgement: three weeks of two sessions, within the two to four weeks of the trials
RETURN_SESSIONS = 2  # judgement: one or two sessions are enough to cut the cost of a return
SLOTS = ("a", "b")  # definition: A first in an even week counted from the cycle start, B first in an odd one
EQUIPMENT = (  # definition: the codes the athlete picks from, validated on 2026-11-28
    "dumbbells",
    "heavy_dumbbells",
    "kettlebell",
    "barbell",
    "pull_up_bar",
    "bench",
    "gym_ball",
    "jump_rope",
)
HEAVY = ("barbell", "heavy_dumbbells")  # judgement: two 25 kg dumbbells reach the load of a heavy lunge
# Convention: the first piece declared in this order carries the load; a kettlebell is never heavy.
ONE_LEG_LOAD = ("heavy_dumbbells", "barbell", "dumbbells", "kettlebell")
HIP_LOAD = ("barbell", "heavy_dumbbells", "kettlebell", "dumbbells")
CALF_LOAD = ("heavy_dumbbells", "dumbbells", "kettlebell")

# Judgement, from the trials of heavy training in runners: (from level, main sets and reps, reserve, rest
# of the main exercise, calf sets and reps, contacts), the contacts the same with or without a heavy load.
DOSES = (
    (0, (2, 12), 4, 90, (2, 12), 30),
    (2, (3, 10), 3, 90, (2, 10), 40),
    (4, (3, 8), 3, 120, (2, 8), 50),
    (6, (3, 6), 2, 150, (3, 8), 50),
    (14, (4, 5), 2, 150, (3, 6), 50),
)
LIGHT_MAIN = ((3, 10), 2, 90)  # judgement: six reps two short of failure mean nothing at a light load
# Judgement: (from level, sets and reps) of the kettlebell swing and its rest, at most half the volume of the
# heaviest of these trials where it is the main exercise (12 sets of 30 s; they run 8 to 12 sets of 20 to 30 s with
# 10 to 60 s of rest: Lake & Lauder 2012, Holmstrup 2016, Jay 2011) so that a session lasts 20 minutes at most. A
# ballistic set keeps no reserve.
SWING_DOSES = ((0, (3, 10)), (2, (4, 15)), (6, (6, 15)))
SWING_REST_S = 30
BODYWEIGHT_CALF = (2, 15)  # judgement
REST_AFTER_CALF_S = 30  # judgement: never less between the calves done in a rest and the next heavy set
CALF_HOLD_S = 3  # judgement: the tendon answers to a load held at the top
PLYO_REST_S = 30  # judgement
PLYO_SET = 10  # judgement: contacts in a set
LIGHT_SHARE = 0.6  # judgement: a lighter week cuts the volume, not the load
MIN_SETS = 2  # judgement
# Convention of the tempo of a set.
REP_S = 4
SWING_REP_S = 2  # convention: 30 swings a minute
CALF_REP_S = 5
CONTACT_S = 2
WORK_ROUND_S = 5  # convention: the work of a set is timed to the next 5 s above its reps at their tempo
# Judgement: with no button to press, the time to set up the next exercise and to change a loaded side.
SETUP_S = 15
SIDE_SWITCH_S = 5
# Convention, not a trial: which jumps go with which block of the cycle once the lead-in is over.
PLYO_BY_BLOCK = {
    "threshold": ("jump_squat", "lateral_leap_and_hop"),
    "vo2max": ("jump_squat", "jump_lunge"),
    "hills": ("jump_lunge", "lateral_leap_and_hop"),
}
# Definition: the rank of a day for the default placement, after a quality run first.
DAY_RANK = {"quality": 0, "easy": 1, "rest": 1, "long": 2}
AVOID_RANK = 3  # definition
# Judgement: a caution the athlete asked for, never two strength sessions on one day or on two days running.
STRENGTH_GAP_DAYS = 2
NOT_GIVEN = ("pause", "race")  # definition: days the default placement never gives

# Definition: the Garmin Connect catalogue pair of each exercise, by what carries its load (garminconnect 0.3.20).
GARMIN = {
    ("leg_swings", "bodyweight"): ("WARM_UP", "FORWARD_AND_BACKWARD_LEG_SWINGS"),
    ("air_squat", "bodyweight"): ("SQUAT", "AIR_SQUAT"),
    ("hip_raise", "bodyweight"): ("HIP_RAISE", "HIP_RAISE"),
    ("lateral_band_walk", "bands"): ("BANDED_EXERCISES", "LATERAL_BAND_WALKS"),
    ("jump_rope", "bodyweight"): ("CARDIO", "JUMP_ROPE"),
    ("jump_squat", "bodyweight"): ("PLYO", "BODY_WEIGHT_JUMP_SQUAT"),
    ("lateral_leap_and_hop", "bodyweight"): ("PLYO", "LATERAL_LEAP_AND_HOP"),
    ("jump_lunge", "bodyweight"): ("PLYO", "ALTERNATING_JUMP_LUNGE"),
    ("bulgarian_split_squat", "dumbbells"): ("LUNGE", "DUMBBELL_BULGARIAN_SPLIT_SQUAT"),
    ("bulgarian_split_squat", "heavy_dumbbells"): ("LUNGE", "DUMBBELL_BULGARIAN_SPLIT_SQUAT"),
    ("bulgarian_split_squat", "kettlebell"): ("LUNGE", "DUMBBELL_BULGARIAN_SPLIT_SQUAT"),
    ("split_squat", "barbell"): ("LUNGE", "BARBELL_SPLIT_SQUAT"),
    ("split_squat", "bodyweight"): ("LUNGE", "LUNGE"),
    ("step_up", "dumbbells"): ("SQUAT", "DUMBBELL_STEP_UP"),
    ("step_up", "heavy_dumbbells"): ("SQUAT", "DUMBBELL_STEP_UP"),
    ("step_up", "barbell"): ("SQUAT", "BARBELL_STEP_UP"),
    ("step_up", "kettlebell"): ("SQUAT", "WEIGHTED_STEP_UP"),
    ("step_up", "bodyweight"): ("SQUAT", "STEP_UP"),
    ("reverse_lunge", "dumbbells"): ("LUNGE", "DUMBBELL_REVERSE_LUNGE"),
    ("reverse_lunge", "heavy_dumbbells"): ("LUNGE", "DUMBBELL_REVERSE_LUNGE"),
    ("reverse_lunge", "barbell"): ("LUNGE", "BARBELL_REVERSE_LUNGE"),
    ("reverse_lunge", "kettlebell"): ("LUNGE", "WEIGHTED_LUNGE"),
    ("walking_lunge", "bodyweight"): ("LUNGE", "WALKING_LUNGE"),
    ("deadlift", "barbell"): ("DEADLIFT", "BARBELL_DEADLIFT"),
    ("deadlift", "dumbbells"): ("DEADLIFT", "DUMBBELL_DEADLIFT"),
    ("deadlift", "heavy_dumbbells"): ("DEADLIFT", "DUMBBELL_DEADLIFT"),
    ("single_leg_deadlift", "dumbbells"): ("DEADLIFT", "SINGLE_LEG_ROMANIAN_DEADLIFT_WITH_DUMBBELL"),
    ("single_leg_deadlift", "heavy_dumbbells"): ("DEADLIFT", "SINGLE_LEG_ROMANIAN_DEADLIFT_WITH_DUMBBELL"),
    ("single_leg_deadlift", "kettlebell"): ("DEADLIFT", "SINGLE_LEG_ROMANIAN_DEADLIFT_WITH_DUMBBELL"),
    ("single_leg_deadlift", "barbell"): ("DEADLIFT", "SINGLE_LEG_BARBELL_DEADLIFT"),
    ("kettlebell_swing", "kettlebell"): ("HIP_RAISE", "KETTLEBELL_SWING"),
    ("single_leg_hip_raise", "bodyweight"): ("HIP_RAISE", "SINGLE_LEG_HIP_RAISE"),
    ("single_leg_calf_raise", "dumbbells"): ("CALF_RAISE", "SINGLE_LEG_STANDING_DUMBBELL_CALF_RAISE"),
    ("single_leg_calf_raise", "heavy_dumbbells"): ("CALF_RAISE", "SINGLE_LEG_STANDING_DUMBBELL_CALF_RAISE"),
    ("single_leg_calf_raise", "kettlebell"): ("CALF_RAISE", "SINGLE_LEG_STANDING_DUMBBELL_CALF_RAISE"),
    ("single_leg_calf_raise", "bodyweight"): ("CALF_RAISE", "SINGLE_LEG_STANDING_CALF_RAISE"),
    ("runners_lunge_to_balance", "bodyweight"): ("LUNGE", "RUNNERS_LUNGE_TO_BALANCE"),
    ("t_rotation_balance", "bodyweight"): ("TOTAL_BODY", "STANDING_T_ROTATION_BALANCE"),
    ("side_plank", "bodyweight"): ("PLANK", "SIDE_PLANK"),
    ("side_plank_feet_on_bench", "bodyweight"): ("PLANK", "SIDE_PLANK_WITH_FEET_ON_BENCH"),
    ("dead_bug", "bodyweight"): ("HIP_STABILITY", "DEAD_BUG"),
    ("hanging_knee_raise", "bodyweight"): ("LEG_RAISE", "HANGING_LEG_RAISE"),
    ("swiss_ball_rollout", "bodyweight"): ("CORE", "SWISS_BALL_ROLLOUT"),
    ("quadruped_leg_lift", "bodyweight"): ("HIP_STABILITY", "QUADRUPED_WITH_LEG_LIFT"),
    ("mountain_climber", "bodyweight"): ("PLANK", "MOUNTAIN_CLIMBER"),
}
GARMIN_ON_BENCH = {"single_leg_hip_raise": ("HIP_RAISE", "SINGLE_LEG_HIP_RAISE_WITH_FOOT_ON_BENCH")}  # definition


def lifting_days(activities: Iterable[Activity], today: date, history_days: int) -> list[date]:
    """Days of the strength sessions recorded, oldest first, one a day and with no cap on a week.

    The day is the one the activity was recorded on in its own time zone, never its start in UTC.
    """
    return sorted(
        {
            a.day
            for a in activities
            if a.sport == "strength"
            and a.sub_sport == "generic"
            and a.minutes >= STRENGTH_MINUTES
            and 0 <= (today - a.day).days <= history_days
        }
    )


def counted(activities: Iterable[Activity], today: date, history_days: int) -> list[date]:
    """Days of the strength sessions that count, oldest first: one a day, two a week from Monday to Sunday."""
    per_week: dict[date, int] = {}
    out = []
    for d in lifting_days(activities, today, history_days):
        start = d - timedelta(days=d.weekday())
        if per_week.get(start, 0) < WEEK_SESSIONS:
            per_week[start] = per_week.get(start, 0) + 1
            out.append(d)
    return out


def level(sessions: list[date], monday: date) -> tuple[int, bool]:
    """Level of the week of a Monday, replayed from the sessions before it, and whether it was brought down.

    A gap of more than four weeks, between two sessions or from the last one to the Monday, brings the level
    down to two sessions short of the end of the lead-in.
    """
    value, returning = 0, False
    last: date | None = None
    for d in [*(s for s in sessions if s < monday), monday]:
        if last is not None and (d - last).days > STRENGTH_RESET_DAYS:
            lowered = min(value, LEAD_IN_SESSIONS - RETURN_SESSIONS)
            returning = returning or lowered < value
            value = lowered
        if d == monday:
            break
        value = min(value + 1, STRENGTH_TOP)
        returning = returning and value < LEAD_IN_SESSIONS
        last = d
    return value, returning


def source(equipment: Collection[str], order: tuple[str, ...]) -> str:
    """What carries the load of an exercise: the first piece declared in its order, else the body."""
    return next((item for item in order if item in equipment), "bodyweight")


def exercise(
    code: str,
    load: str,
    sets: int,
    *,
    reps: int | None = None,
    tempo: int = REP_S,
    seconds: int | None = None,
    per_side: bool = False,
    reserve: int | None = None,
    hold: int | None = None,
    rest: int = 0,
    during_rest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One exercise as a watch step reads it: a duration, the reps it stands for, the rest and the number of sets.

    A set counted in reps lasts its reps at their tempo, in seconds, rounded up to the next five; a set held for a
    time has no reps. during_rest: the exercise done in the rests of this one, if any.
    """
    if seconds is None and reps is not None:
        seconds = math.ceil(reps * tempo / WORK_ROUND_S) * WORK_ROUND_S
    return {
        "code": code,
        "load": load,
        "sets": sets,
        "reps": reps,
        "seconds": seconds,
        "is_per_side": per_side,
        "reserve": reserve,
        "hold_seconds": hold,
        "rest_seconds": rest,
        "during_rest": during_rest,
    }


def garmin_pair(item: dict[str, Any], equipment: Collection[str]) -> tuple[str, str]:
    """Category and exercise of the Garmin Connect catalogue for an exercise of a session."""
    if "bench" in equipment and item["code"] in GARMIN_ON_BENCH:
        return GARMIN_ON_BENCH[item["code"]]
    return GARMIN[item["code"], item["load"]]


def fewer(sets: int, light: bool) -> int:
    """Sets of a lighter week: one less, never under two."""
    return max(MIN_SETS, sets - 1) if light else sets


def content(slot: str, value: int, equipment: Collection[str], block: str, light: bool) -> dict[str, Any]:
    """What one session holds at a level: its blocks, how long it lasts, its stage and whether it is heavy."""
    reserve: int | None
    _, main_dose, reserve, main_rest, calf_dose, contacts = next(row for row in reversed(DOSES) if row[0] <= value)
    heavy_stage = value >= LEAD_IN_SESSIONS
    bench = "bench" in equipment

    one_leg = source(equipment, ONE_LEG_LOAD)
    if slot == "a":
        main = ("split_squat" if one_leg in ("barbell", "bodyweight") else "bulgarian_split_squat", one_leg)
    else:
        hip = source(equipment, HIP_LOAD)
        hip_code = {"kettlebell": "kettlebell_swing", "bodyweight": "single_leg_hip_raise"}.get(hip, "deadlift")
        main = (hip_code, hip)
    is_heavy = main[1] in HEAVY
    tempo = REP_S
    if main[0] == "kettlebell_swing":
        main_dose = next(row for row in reversed(SWING_DOSES) if row[0] <= value)[1]
        reserve, main_rest, tempo = None, SWING_REST_S, SWING_REP_S
    elif heavy_stage and not is_heavy:
        main_dose, reserve, main_rest = LIGHT_MAIN

    calf_load = source(equipment, CALF_LOAD)
    if calf_load == "bodyweight":
        calf_dose = BODYWEIGHT_CALF

    if value < 2:
        jumps: tuple[str, ...] = ("jump_squat",)
    elif not heavy_stage:
        jumps = ("jump_squat", "lateral_leap_and_hop")
    else:
        jumps = PLYO_BY_BLOCK[block]
    jump_sets = contacts // PLYO_SET
    if light:
        jump_sets = max(len(jumps), round(jump_sets * LIGHT_SHARE))
    # The sets are shared out between the jumps, the first ones taking the odd one, so that no contact is lost.
    plyometric = [
        exercise(
            code,
            "bodyweight",
            jump_sets // len(jumps) + int(i < jump_sets % len(jumps)),
            reps=PLYO_SET,
            tempo=CONTACT_S,
            rest=PLYO_REST_S,
        )
        for i, code in enumerate(jumps)
    ]

    main_sets = fewer(main_dose[0], light)
    # The calves keep their own sets, in the first rests of the heavy exercise and never more than its sets.
    calf = exercise(
        "single_leg_calf_raise",
        calf_load,
        min(fewer(calf_dose[0], light), main_sets),
        reps=calf_dose[1],
        tempo=CALF_REP_S,
        per_side=True,
        hold=CALF_HOLD_S,
    )
    calf["rest_seconds"] = rest_after(calf, main_rest)
    strength = [
        exercise(
            main[0],
            main[1],
            main_sets,
            reps=main_dose[1],
            tempo=tempo,
            per_side=main[0] not in ("deadlift", "kettlebell_swing"),
            reserve=reserve,
            rest=main_rest,
            during_rest=calf,
        )
    ]
    if slot == "a":
        plank = "side_plank"
        trunk = (
            exercise("hanging_knee_raise", "bodyweight", 1, reps=8)
            if "pull_up_bar" in equipment
            else exercise("dead_bug", "bodyweight", 1, reps=8, per_side=True)
        )
    else:
        plank = "side_plank_feet_on_bench" if bench else "side_plank"
        trunk = (
            exercise("swiss_ball_rollout", "bodyweight", 1, reps=8)
            if "gym_ball" in equipment
            else exercise("mountain_climber", "bodyweight", 1, seconds=30)
        )
    core = [exercise(plank, "bodyweight", 1, seconds=30, per_side=True), trunk]

    blocks: list[dict[str, Any]] = []
    if "jump_rope" in equipment:
        blocks.append({"kind": "warmup", "exercises": [exercise("jump_rope", "bodyweight", 1, seconds=60)]})
    blocks += [
        {"kind": "plyometric", "exercises": plyometric},
        {"kind": "strength", "exercises": strength},
        {"kind": "core", "exercises": core},
    ]
    return {
        "minutes": minutes(blocks),
        "stage": "heavy" if heavy_stage else "lead_in",
        "is_heavy": is_heavy,
        "is_light": light,
        "blocks": blocks,
    }


def setup_seconds(first: bool) -> int:
    """Rest before an exercise to set it up: none before the first one."""
    return 0 if first else SETUP_S


def side_switch_seconds(item: dict[str, Any]) -> int:
    """Rest between the two sides of a set: only a load has to change hands."""
    return SIDE_SWITCH_S if item["is_per_side"] and item["load"] != "bodyweight" else 0


def set_seconds(item: dict[str, Any]) -> int:
    """Timed work of one set: on both sides with the change of sides between them when it is done on each side."""
    sides = 2 if item["is_per_side"] else 1
    return item["seconds"] * sides + side_switch_seconds(item)


def rest_after(during: dict[str, Any], rest: int) -> int:
    """What is left of the rest of a set once an exercise is set up and done in it, never under `REST_AFTER_CALF_S`."""
    return max(rest - setup_seconds(False) - set_seconds(during), REST_AFTER_CALF_S)


def minutes(blocks: list[dict[str, Any]]) -> int:
    """Duration of a session as the watch runs it, rounded up to the minute.

    Every exercise is set up but the first, then each set lasts its timed work and is followed by its rest but for
    the last one. An exercise done in the rests takes the first ones: after each of its sets, set up first, comes
    what is left of the rest, unless the set of the heavy exercise was its last.
    """
    total = 0
    for i, item in enumerate(item for b in blocks for item in b["exercises"]):
        total += setup_seconds(i == 0)
        total += item["sets"] * set_seconds(item) + (item["sets"] - 1) * item["rest_seconds"]
        if (during := item["during_rest"]) is not None:
            total += during["sets"] * (setup_seconds(False) + set_seconds(during))
            total += min(during["sets"], item["sets"] - 1) * (during["rest_seconds"] - item["rest_seconds"])
    return math.ceil(total / 60)


def rank(d: date, kinds: dict[date, str], today: date, held: bool, lead_in: bool) -> int:
    """Rank of a day for a strength session, lowest first: after a quality run, then an easy day, then the long run.

    A day before a quality run or a race is avoided, and in the lead-in also two days before a quality run or
    the day before the long run; so is today when this morning's or last night's signals hold the hard session
    back. A day past Sunday is free.
    """
    after = kinds.get(d + timedelta(days=1))
    if after in ("quality", "race") or (d == today and held):
        return AVOID_RANK
    if lead_in and (after == "long" or kinds.get(d + timedelta(days=2)) == "quality"):
        return AVOID_RANK
    return DAY_RANK[kinds[d]]


def neighbour(d: date, others: Iterable[date]) -> bool:
    """Whether a day is one of `others`, the day before one of them or the day after."""
    return any(abs((d - o).days) < STRENGTH_GAP_DAYS for o in others)


def offered(today: date, fixed: Collection[date]) -> list[date]:
    """Days from today to Sunday that are no neighbour of a fixed day."""
    days = (today + timedelta(days=k) for k in range(7 - today.weekday()))
    return [d for d in days if not neighbour(d, fixed)]


def default_days(
    count: int, today: date, kinds: dict[date, str], fixed: Collection[date], held: bool, lead_in: bool
) -> list[tuple[date, int]]:
    """Days picked one by one for the sessions with no day of their own, earliest first, with their rank.

    fixed: the days that already hold a strength session, done or given. A day is picked best rank first, then
    earliest, among the days from today to Sunday the default placement gives that are no neighbour of a fixed
    day or of a day picked before it; fewer than `count` are picked when no such day is left.
    """
    taken = list(fixed)
    picked: list[tuple[date, int]] = []
    while len(picked) < count:
        free = [d for d in offered(today, taken) if d in kinds and kinds[d] not in NOT_GIVEN]
        if not free:
            break
        best = min(free, key=lambda d: (rank(d, kinds, today, held, lead_in), d))
        picked.append((best, rank(best, kinds, today, held, lead_in)))
        taken.append(best)
    return sorted(picked)


def week(
    activities: Iterable[Activity],
    today: date,
    block: str,
    cycle_week: int,
    mode: str,
    paused: bool,
    enabled: bool,
    held: bool,
    kinds: dict[date, str],
    equipment: Collection[str],
    preferred: dict[str, int],
    moves: dict[str, date],
    history_days: int,
) -> dict[str, Any]:
    """The strength sessions of the week of a day, done or still to come, in the order of the week.

    cycle_week: weeks from the start of the cycle to this Monday, whose parity sets the order. kinds: the run
    of each day from today to Sunday. preferred: weekday the athlete picked for session a or b. moves: day a
    session ("strength_a" or "strength_b") was moved to this week. history_days: how far back a session counts.
    The n-th session done this week, whatever its day, is the n-th of the order. No session to come is given on
    a neighbour of another strength session: one recorded, even past the two of a week, then one moved, then one
    on its preferred day unless past, each in the order of the week, then the default placement. A move or a
    preferred day that is a neighbour of a session already given is not kept, and a session left with no day is
    not listed.
    move_days: the days from today to Sunday a session to come can be moved to, no neighbour of a session
    recorded nor of the other one's kept move. enabled: false when the athlete turned strength training off,
    which empties the week as a pause does.
    """
    if paused or not enabled:
        return {"sessions": []}
    start = today - timedelta(days=today.weekday())
    sunday = start + timedelta(days=6)
    order = SLOTS if cycle_week % 2 == 0 else SLOTS[::-1]
    sessions = counted(activities, today, history_days)
    done = [d for d in sessions if d >= start]
    base, returning = level(sessions, start)
    levels = [min(base + i, STRENGTH_TOP) for i in range(len(order))]
    light = mode == "light"

    out: list[dict[str, Any]] = []
    for i, slot in enumerate(order):
        reasons: list[dict[str, Any]] = []
        if levels[i] < LEAD_IN_SESSIONS:
            reasons.append({"code": "return" if returning else "lead_in", "left": LEAD_IN_SESSIONS - levels[i]})
        session: dict[str, Any] = {
            "slot": slot,
            "is_done": i < len(done),
            **content(slot, levels[i], equipment, block, light),
        }
        if light:
            reasons.append({"code": "light_week", "left": None})
        if session["stage"] == "heavy" and not session["is_heavy"]:
            reasons.append({"code": "no_heavy_load", "left": None})
        session["reasons"] = reasons
        out.append(session)

    days: list[date | None] = [done[i] if i < len(done) else None for i in range(len(order))]
    recorded = lifting_days(activities, today, history_days)
    fixed = list(recorded)
    kept: dict[int, date] = {}
    for i, slot in enumerate(order):
        moved = moves.get(f"strength_{slot}")
        if days[i] is not None or moved is None or not today <= moved <= sunday:
            continue
        if not neighbour(moved, fixed):
            days[i] = kept[i] = moved
            fixed.append(moved)
            out[i]["reasons"].insert(0, {"code": "moved", "left": None})
    for i, slot in enumerate(order):
        if days[i] is not None or slot not in preferred:
            continue
        chosen = start + timedelta(days=preferred[slot])
        if chosen >= today and not neighbour(chosen, fixed):
            days[i] = chosen
            fixed.append(chosen)
            out[i]["reasons"].insert(0, {"code": "preferred", "left": None})

    waiting = [i for i, d in enumerate(days) if d is None]
    lead_in = any(levels[i] < LEAD_IN_SESSIONS for i in waiting)
    for i, (d, r) in zip(waiting, default_days(len(waiting), today, kinds, fixed, held, lead_in), strict=False):
        days[i] = d
        if r == 0:
            out[i]["reasons"].insert(0, {"code": "after_quality", "left": None})
        elif r == AVOID_RANK and kinds.get(d + timedelta(days=1)) == "quality":
            out[i]["reasons"].insert(0, {"code": "eve_of_quality", "left": None})

    for i, session in enumerate(out):
        other_moves = [d for j, d in kept.items() if j != i]
        free = [] if session["is_done"] else offered(today, [*recorded, *other_moves])
        session["move_days"] = [d.isoformat() for d in free]
    return {"sessions": [{**s, "day": d.isoformat()} for s, d in zip(out, days, strict=True) if d is not None]}
