"""The light week: the fourth of each block, or any week a sign on Monday lightens."""

import statistics
from datetime import date, timedelta

import pytest

from modules.training_status import ahead, suggest
from modules.training_status.suggest import Day, View

from .test_goal import RACE, goal, morning, steady
from .test_intent import last_weeks
from .test_suggest import MONDAY, routine, suggested, view

FOURTH = MONDAY + timedelta(weeks=3)


def is_fourth(start: date) -> bool:
    return suggest.block(start)[1] == suggest.BLOCK_WEEKS - 1


def usual_of(v: View, start: date) -> float:
    return statistics.median(sum(d.load for d in w) for w in suggest.past_weeks(v, start, suggest.USUAL_WEEKS))


@pytest.mark.parametrize("history", [steady, routine], ids=["full weeks before", "a lighter week before"])
def test_the_fourth_week_of_a_block_aims_at_the_light_share_of_the_usual_load(history):
    assert is_fourth(FOURTH)
    v = view(FOURTH, history(FOURTH))
    target, why = suggest.week_target(v, FOURTH)
    assert why == {"code": "light_block"}
    assert target == pytest.approx(suggest.LIGHT_SHARE * usual_of(v, FOURTH))


@pytest.mark.parametrize("start", [FOURTH, FOURTH + timedelta(weeks=1)])
def test_a_sign_on_monday_lightens_any_week_and_names_the_sign(start):
    v = view(start, routine(start), monday_signals=["sleep_below_usual"])
    target, why = suggest.week_target(v, start)
    assert why["code"] == "light_signals"
    assert target == pytest.approx(suggest.LIGHT_SHARE * usual_of(v, start))


def test_a_fourth_week_held_back_by_a_return_is_not_a_light_one():
    assert is_fourth(FOURTH)
    _, week = suggest.plan(view(FOURTH, last_weeks(FOURTH, 2, 0.5)))
    assert week["target_why"]["code"] == "gradual_return"
    assert week["mode"] != "light"


def test_the_whole_fourth_week_is_a_light_one():
    v = view(FOURTH)
    plan, week = suggest.plan(v)
    assert week["mode"] == "light"
    assert week["target_why"] == {"code": "light_block"}
    sessions = [s.session for s in plan.values() if s.kind == "quality"]
    assert len(sessions) == 2
    assert [(x["reps"], x["rep_seconds"]) for x in sessions] == [suggest.SESSIONS[x["type"]][2] for x in sessions]
    long_km = suggest.long_run(v, FOURTH)[0]
    assert week["long_km"] == pytest.approx(suggest.LIGHT_SHARE * long_km)
    assert week["long_km"] > suggest.LONG_MIN * suggest.rates(v, FOURTH)[2], "not lifted to the floor"


def test_the_strength_sessions_of_a_fourth_week_are_light():
    out = suggested(FOURTH)
    assert out["week"]["mode"] == "light" and out["week"]["target_why"]["code"] == "light_block"
    sessions = out["strength"]["sessions"]
    assert sessions and all(s["is_light"] for s in sessions)


def test_a_new_account_is_served_a_plan_on_a_fourth_week():
    plan, week = suggest.plan(view(FOURTH, {}))
    assert sorted(plan) == [FOURTH + timedelta(days=k) for k in range(7)]
    assert week["target_why"]["code"] == "light_block"


def test_the_fourth_week_of_each_phase_of_a_goal():
    seen: dict[str, set[str]] = {}
    before_taper = 0
    for race_day in (RACE, RACE + timedelta(weeks=1), RACE + timedelta(weeks=2)):
        race = goal("marathon", race_day)
        for k in range(-30, 9):
            start = suggest.monday(race_day) + timedelta(weeks=k)
            if not is_fourth(start):
                continue
            v = morning(start, race, steady(start))
            c = suggest.countdown(v, start)
            phase = "none" if c is None else c.phase
            _, why = suggest.week_target(v, start, c)
            if c is not None and c.phase == "specific" and start + timedelta(weeks=1) == min(c.excluded):
                before_taper += 1
                assert why["code"] == "usual", start
                continue
            seen.setdefault(phase, set()).add(why["code"] if why["code"] != "taper" else f"taper/{why['was']}")
    assert before_taper == 1
    assert seen == {
        "general": {"light_block"},
        "lead": {"light_block"},
        "specific": {"light_block"},
        "taper": {"taper/usual"},
        "race": {"taper/usual"},
        "recovery": {"light_block"},
        "after": {"light_block"},
        "none": {"light_block"},
    }


@pytest.mark.parametrize("signals", [[], ["sleep_below_usual"]])
def test_a_fourth_week_in_the_taper_is_tapered_from_what_it_would_have_aimed_at(signals):
    start = suggest.monday(RACE) - timedelta(weeks=2)
    v = morning(start, goal("marathon"), steady(start), monday_signals=signals)
    c = suggest.countdown(v, start)
    assert is_fourth(start) and c is not None and c.phase == "taper"
    _, why = suggest.week_target(v, start, c)
    assert why["code"] == "taper"
    assert why["was"] == ("light_signals" if signals else "usual")


def test_a_plan_run_to_the_letter_lightens_each_fourth_week_and_still_rises():
    days: dict[date, Day] = steady(MONDAY)
    seen = []
    for k in range(3 * suggest.BLOCK_WEEKS):
        start = MONDAY + timedelta(weeks=k)
        week, info = suggest.plan(view(start, days))
        seen.append((info["block_week"], info["target_why"]["code"], info["mode"], info["target"]))
        days |= {d: ahead.as_done(s) for d, s in week.items()}
    assert [w for w, *_ in seen] == [1, 2, 3, 4] * 3
    assert [(code, mode) for w, code, mode, _ in seen if w == suggest.BLOCK_WEEKS] == [("light_block", "light")] * 3
    assert all(mode == "normal" and code == "usual" for w, code, mode, _ in seen if w != suggest.BLOCK_WEEKS)
    third = [target for w, *_, target in seen if w == 3]
    assert third[2] > third[0]


def test_a_fourth_week_starts_from_the_base_and_the_plan_shortens_it_once():
    v = view(FOURTH)
    km, base, _ = suggest.long_run(v, FOURTH)
    assert km == pytest.approx(base)
    _, week = suggest.plan(v)
    assert week["long_km"] == pytest.approx(suggest.LIGHT_SHARE * base)


def test_a_plan_run_to_the_letter_brings_the_long_run_up_block_after_block():
    days: dict[date, Day] = steady(MONDAY)
    by_block: list[list[float]] = [[], []]
    for k in range(2 * suggest.BLOCK_WEEKS):
        start = MONDAY + timedelta(weeks=k)
        week, info = suggest.plan(view(start, days))
        by_block[k // suggest.BLOCK_WEEKS].append(info["long_km"])
        days |= {d: ahead.as_done(s) for d, s in week.items()}
    assert suggest.block(MONDAY)[1] == 0
    assert by_block[1][0] >= by_block[0][0]
    assert all(kms[3] < min(kms[:3]) for kms in by_block), by_block
