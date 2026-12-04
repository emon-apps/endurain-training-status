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

STRENGTH_MINUTES = 20.0  # judgement: the shortest planned session lasts 30 min, a lunchtime routine 10
WEEK_SESSIONS = 2  # judgement: the dose of the trials in runners
STRENGTH_TOP = 14  # judgement: seven weeks of two sessions to reach the last step of the table
STRENGTH_RESET_DAYS = 28  # judgement: past four weeks off the level comes down; trial gains last four or five weeks
LEAD_IN_SESSIONS = 6  # judgement: three weeks of two sessions, within the two to four weeks of the trials
RETURN_SESSIONS = 2  # judgement: one or two sessions are enough to cut the cost of a return
SLOTS = ("a", "b")  # definition: A first in an even week counted from the cycle start, B first in an odd one
EQUIPMENT = (  # definition: the codes the athlete picks from, validated on 2026-11-28
    "bands",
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
DEADLIFT_LOAD = ("barbell", "heavy_dumbbells", "dumbbells", "kettlebell")
CALF_LOAD = ("heavy_dumbbells", "dumbbells", "kettlebell")

# Judgement, from the trials of heavy training in runners: (from level, main sets and reps, reserve, rest
# of the main exercise, secondary sets and reps, calf sets and reps, contacts with and without a heavy load).
DOSES = (
    (0, (2, 12), 4, 90, (2, 12), (2, 12), (30, 40)),
    (2, (3, 10), 3, 90, (2, 10), (2, 10), (40, 60)),
    (4, (3, 8), 3, 120, (2, 8), (2, 8), (50, 80)),
    (6, (3, 6), 2, 150, (3, 6), (3, 8), (50, 80)),
    (14, (4, 5), 2, 150, (3, 6), (3, 6), (50, 80)),
)
LIGHT_MAIN = ((3, 10), 2, 90, (2, 10))  # judgement: six reps two short of failure mean nothing at a light load
BODYWEIGHT_CALF = (2, 15)  # judgement
SECONDARY_REST_S = 90  # judgement
CALF_REST_S = 45  # judgement
CALF_HOLD_S = 3  # judgement: the tendon answers to a load held at the top
PLYO_REST_S = 20  # judgement
PLYO_SET = 5  # judgement: contacts in a set
ANKLE_REST_S = 15  # judgement
CORE_REST_S = 20  # judgement
LIGHT_SHARE = 0.6  # judgement: a lighter week cuts the volume, not the load
MIN_SETS = 2  # judgement
# Convention of the duration: a flat warm-up, then the work and the rest of each set.
WARMUP_MINUTES = 5
REP_S = 4
CALF_REP_S = 5
CONTACT_S = 2
ROUND_MINUTES = 5
# Convention, not a trial: which jumps go with which block of the cycle once the lead-in is over.
PLYO_BY_BLOCK = {
    "threshold": ("jump_squat", "lateral_leap_and_hop"),
    "vo2max": ("jump_squat", "jump_lunge"),
    "hills": ("jump_lunge", "lateral_leap_and_hop"),
}
# Definition: the rank of a day for the default placement, after a quality run first.
DAY_RANK = {"quality": 0, "easy": 1, "rest": 1, "long": 2}
AVOID_RANK = 3  # definition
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
    ("split_squat", "dumbbells"): ("SQUAT", "DUMBBELL_SPLIT_SQUAT"),
    ("split_squat", "heavy_dumbbells"): ("SQUAT", "DUMBBELL_SPLIT_SQUAT"),
    ("split_squat", "barbell"): ("LUNGE", "BARBELL_SPLIT_SQUAT"),
    ("split_squat", "kettlebell"): ("LUNGE", "WEIGHTED_LUNGE"),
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
    ("deadlift", "kettlebell"): ("DEADLIFT", "KETTLEBELL_DEADLIFT"),
    ("single_leg_deadlift", "dumbbells"): ("DEADLIFT", "SINGLE_LEG_ROMANIAN_DEADLIFT_WITH_DUMBBELL"),
    ("single_leg_deadlift", "heavy_dumbbells"): ("DEADLIFT", "SINGLE_LEG_ROMANIAN_DEADLIFT_WITH_DUMBBELL"),
    ("single_leg_deadlift", "kettlebell"): ("DEADLIFT", "SINGLE_LEG_ROMANIAN_DEADLIFT_WITH_DUMBBELL"),
    ("single_leg_deadlift", "barbell"): ("DEADLIFT", "SINGLE_LEG_BARBELL_DEADLIFT"),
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
    ("hanging_knee_raise", "bodyweight"): ("LEG_RAISE", "HANGING_KNEE_RAISE"),
    ("swiss_ball_rollout", "bodyweight"): ("CORE", "SWISS_BALL_ROLLOUT"),
    ("quadruped_leg_lift", "bodyweight"): ("HIP_STABILITY", "QUADRUPED_WITH_LEG_LIFT"),
}
GARMIN_ON_BENCH = {"single_leg_hip_raise": ("HIP_RAISE", "SINGLE_LEG_HIP_RAISE_WITH_FOOT_ON_BENCH")}  # definition


def counted(activities: Iterable[Activity], today: date, history_days: int) -> list[date]:
    """Days of the strength sessions that count, oldest first: one a day, two a week from Monday to Sunday.

    The day is the one the activity was recorded on in its own time zone, never its start in UTC.
    """
    days = sorted(
        {
            a.day
            for a in activities
            if a.sport == "strength"
            and a.sub_sport == "generic"
            and a.minutes >= STRENGTH_MINUTES
            and 0 <= (today - a.day).days <= history_days
        }
    )
    per_week: dict[date, int] = {}
    out = []
    for d in days:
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
    seconds: int | None = None,
    per_side: bool = False,
    reserve: int | None = None,
    hold: int | None = None,
    rest: int = 0,
) -> dict[str, Any]:
    """One exercise as a watch step reads it: reps or a duration, the rest, and the number of sets."""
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
    _, main_dose, reserve, main_rest, secondary_dose, calf_dose, contacts = next(
        row for row in reversed(DOSES) if row[0] <= value
    )
    heavy_stage = value >= LEAD_IN_SESSIONS
    bench = "bench" in equipment

    one_leg = source(equipment, ONE_LEG_LOAD)
    if slot == "a":
        if one_leg == "bodyweight":
            main = ("split_squat", one_leg)
            secondary = ("single_leg_hip_raise", one_leg)
        else:
            dumbbell = one_leg in ("dumbbells", "heavy_dumbbells")
            main = ("bulgarian_split_squat" if dumbbell and bench else "split_squat", one_leg)
            secondary = ("single_leg_deadlift", one_leg)
    else:
        pull = source(equipment, DEADLIFT_LOAD)
        main = ("deadlift", pull) if pull != "bodyweight" else ("single_leg_hip_raise", pull)
        if bench:
            secondary = ("step_up", one_leg)
        else:
            secondary = ("reverse_lunge", one_leg) if one_leg != "bodyweight" else ("walking_lunge", one_leg)
    is_heavy = main[1] in HEAVY
    if heavy_stage and not is_heavy:
        main_dose, reserve, main_rest, secondary_dose = LIGHT_MAIN

    calf_load = source(equipment, CALF_LOAD)
    if calf_load == "bodyweight":
        calf_dose = BODYWEIGHT_CALF

    warmup = [
        exercise("leg_swings", "bodyweight", 1, reps=10, per_side=True),
        exercise("air_squat", "bodyweight", 1, reps=12),
        exercise("hip_raise", "bodyweight", 1, reps=12),
    ]
    if "bands" in equipment:
        warmup.append(exercise("lateral_band_walk", "bands", 1, reps=12, per_side=True))
    if "jump_rope" in equipment:
        warmup.append(exercise("jump_rope", "bodyweight", 2, seconds=60))

    if value < 2:
        jumps: tuple[str, ...] = ("jump_squat",)
    elif not heavy_stage:
        jumps = ("jump_squat", "lateral_leap_and_hop")
    else:
        jumps = PLYO_BY_BLOCK[block]
    jump_sets = contacts[0 if is_heavy else 1] // len(jumps) // PLYO_SET
    if light:
        jump_sets = max(1, round(jump_sets * LIGHT_SHARE))
    plyometric = [exercise(code, "bodyweight", jump_sets, reps=PLYO_SET, rest=PLYO_REST_S) for code in jumps]

    strength = [
        exercise(
            main[0],
            main[1],
            fewer(main_dose[0], light),
            reps=main_dose[1],
            per_side=main[0] != "deadlift",
            reserve=reserve,
            rest=main_rest,
        ),
        exercise(
            secondary[0],
            secondary[1],
            fewer(secondary_dose[0], light),
            reps=secondary_dose[1],
            per_side=True,
            reserve=reserve,
            rest=SECONDARY_REST_S,
        ),
    ]
    calf = [
        exercise(
            "single_leg_calf_raise",
            calf_load,
            fewer(calf_dose[0], light),
            reps=calf_dose[1],
            per_side=True,
            hold=CALF_HOLD_S,
            rest=CALF_REST_S,
        )
    ]
    balance = "runners_lunge_to_balance" if value < 2 else "t_rotation_balance"
    ankle = [exercise(balance, "bodyweight", 2, reps=6, per_side=True, rest=ANKLE_REST_S)]
    if slot == "a":
        plank = "side_plank"
        trunk = (
            exercise("hanging_knee_raise", "bodyweight", 2, reps=8, rest=CORE_REST_S)
            if "pull_up_bar" in equipment
            else exercise("dead_bug", "bodyweight", 2, reps=8, per_side=True, rest=CORE_REST_S)
        )
    else:
        plank = "side_plank_feet_on_bench" if bench else "side_plank"
        trunk = (
            exercise("swiss_ball_rollout", "bodyweight", 2, reps=8, rest=CORE_REST_S)
            if "gym_ball" in equipment
            else exercise("quadruped_leg_lift", "bodyweight", 2, reps=8, per_side=True, rest=CORE_REST_S)
        )
    core = [exercise(plank, "bodyweight", 2, seconds=30, per_side=True, rest=CORE_REST_S), trunk]

    blocks = [
        {"kind": "warmup", "exercises": warmup},
        {"kind": "plyometric", "exercises": plyometric},
        {"kind": "strength", "exercises": strength},
        {"kind": "calf", "exercises": calf},
        {"kind": "ankle", "exercises": ankle},
        {"kind": "core", "exercises": core},
    ]
    return {
        "minutes": minutes(blocks),
        "stage": "heavy" if heavy_stage else "lead_in",
        "is_heavy": is_heavy,
        "is_light": light,
        "blocks": blocks,
    }


def minutes(blocks: list[dict[str, Any]]) -> int:
    """Duration of a session, rounded up to five minutes: a flat warm-up, then the work and rest of every set."""
    seconds = 0
    for b in blocks:
        if b["kind"] == "warmup":
            continue
        for item in b["exercises"]:
            if item["seconds"] is not None:
                work = item["seconds"]
            elif b["kind"] == "plyometric":
                work = item["reps"] * CONTACT_S
            elif b["kind"] == "calf":
                work = item["reps"] * CALF_REP_S
            else:
                work = item["reps"] * REP_S
            seconds += item["sets"] * (work * (2 if item["is_per_side"] else 1) + item["rest_seconds"])
    return math.ceil((WARMUP_MINUTES + seconds / 60) / ROUND_MINUTES) * ROUND_MINUTES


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


def default_days(
    count: int, today: date, kinds: dict[date, str], taken: set[date], held: bool, lead_in: bool
) -> list[tuple[date, int]]:
    """Days picked one by one for the sessions with no day of their own, earliest first, with their rank.

    taken: the days from yesterday on that already hold a strength session, done or placed.
    """
    near = set(taken)

    def key(d: date) -> tuple[int, int, date]:
        close = any(abs((d - o).days) < 2 for o in near)
        return rank(d, kinds, today, held, lead_in), int(close), d

    sunday = today + timedelta(days=6 - today.weekday())
    free = [d for d in sorted(kinds) if today <= d <= sunday and kinds[d] not in NOT_GIVEN and d not in taken]
    picked: list[tuple[date, int]] = []
    while free and len(picked) < count:
        best = min(free, key=key)
        picked.append((best, key(best)[0]))
        free.remove(best)
        near.add(best)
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
    The n-th session done this week, whatever its day, is the n-th of the order. A session not done keeps its
    move to a day from today to Sunday whatever that day holds, else its preferred day unless past or already
    holding a session done. enabled: false when the athlete turned strength training off, which empties the
    week as a pause does.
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
    days: list[date | None] = []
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
        day: date | None = None
        if i < len(done):
            day = done[i]
        elif (moved := moves.get(f"strength_{slot}")) is not None and today <= moved <= sunday:
            day = moved
            reasons.insert(0, {"code": "moved", "left": None})
        elif slot in preferred and (chosen := start + timedelta(days=preferred[slot])) >= today and chosen not in done:
            day = chosen
            reasons.insert(0, {"code": "preferred", "left": None})
        session["reasons"] = reasons
        out.append(session)
        days.append(day)

    waiting = [i for i, d in enumerate(days) if d is None]
    taken = {d for d in days if d is not None} | {d for d in sessions if d >= today - timedelta(days=1)}
    lead_in = any(levels[i] < LEAD_IN_SESSIONS for i in waiting)
    for i, (d, r) in zip(waiting, default_days(len(waiting), today, kinds, taken, held, lead_in), strict=False):
        days[i] = d
        if r == 0:
            out[i]["reasons"].insert(0, {"code": "after_quality", "left": None})
        elif r == AVOID_RANK and kinds.get(d + timedelta(days=1)) == "quality":
            out[i]["reasons"].insert(0, {"code": "eve_of_quality", "left": None})
    return {"sessions": [{**s, "day": d.isoformat()} for s, d in zip(out, days, strict=True) if d is not None]}
