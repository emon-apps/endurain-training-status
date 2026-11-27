"""Turn the day's suggestion into the steps of a run a watch can guide."""

from datetime import date
from typing import Any

import modules.training_status.contracts as ts_contracts

# A threshold session has a single pace: the watch gets a band this wide on each side of it.
PACE_MARGIN_S = 5


def _clock(seconds: float) -> str:
    seconds = round(seconds)
    return f"{seconds // 60}:{seconds % 60:02d}"


def _paces(session: dict[str, Any]) -> tuple[float | None, float | None]:
    slow, fast = session["pace_slow"], session["pace_fast"]
    if slow is None or fast is None:
        return None, None
    if round(slow) == round(fast):
        return round(slow) + PACE_MARGIN_S, round(fast) - PACE_MARGIN_S
    return round(slow), round(fast)


def _quality(day: date, session: dict[str, Any]) -> ts_contracts.PlannedRun:
    slow, fast = _paces(session)
    rep = ts_contracts.PlannedStep(kind="interval", seconds=session["rep_seconds"], pace_slow=slow, pace_fast=fast)
    steps: list[ts_contracts.PlannedStep | ts_contracts.PlannedRepeat] = [
        ts_contracts.PlannedStep(kind="warmup", seconds=session["warmup_seconds"])
    ]
    if session["reps"] > 1 and session["recovery_seconds"]:
        recovery = ts_contracts.PlannedStep(kind="recovery", seconds=session["recovery_seconds"])
        steps.append(ts_contracts.PlannedRepeat(times=session["reps"], steps=[rep, recovery]))
    else:
        steps.append(ts_contracts.PlannedRepeat(times=session["reps"], steps=[rep]))
    steps.append(ts_contracts.PlannedStep(kind="cooldown", seconds=session["cooldown_seconds"]))
    name = f"Endurain {session['reps']}x{_clock(session['rep_seconds'])}"
    if slow is not None and fast is not None:
        name += f" {_clock(fast)}-{_clock(slow)}"
    return ts_contracts.PlannedRun(day=day, kind="quality", name=name, steps=steps)


def planned_run(suggestion: dict[str, Any]) -> ts_contracts.PlannedRun | None:
    """Build the run suggested for the suggestion's own day.

    The recovery after the last repetition of a repeat is not run.

    Args:
        suggestion: The ``suggestion`` part of the training status.

    Returns:
        The run, or None on a rest or pause day and once today's run is recorded.
    """
    day = date.fromisoformat(str(suggestion["day"]))
    today = next((d for d in suggestion["days"] if date.fromisoformat(str(d["day"])) == day), None)
    if today is None or today.get("is_done") or today["kind"] not in ("easy", "quality", "long"):
        return None
    if today["kind"] == "quality" and today["session"]:
        return _quality(day, today["session"])
    if today["kind"] == "long" and today["distance_km"]:
        km = round(today["distance_km"], 1)
        step = ts_contracts.PlannedStep(kind="run", metres=round(km * 1000))
        return ts_contracts.PlannedRun(day=day, kind="long", name=f"Endurain {km:g} km", steps=[step])
    step = ts_contracts.PlannedStep(kind="run", seconds=today["minutes"] * 60)
    return ts_contracts.PlannedRun(day=day, kind=today["kind"], name=f"Endurain {today['minutes']} min", steps=[step])
