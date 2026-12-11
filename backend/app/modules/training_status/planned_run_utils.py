"""Turn the suggestion of a day into the steps of a run a watch can guide."""

from datetime import date
from typing import Any

import core.i18n as core_i18n
import modules.training_status.contracts as ts_contracts

# A threshold session has a single pace: the watch gets a band this wide on each side of it.
PACE_MARGIN_S = 5


def duration(seconds: int) -> str:
    """Write a repetition's length as the app's titles do, a plain space before each unit.

    Args:
        seconds: Length of the repetition.

    Returns:
        ``40 s``, ``1 min 30``, ``8 min`` or ``1 h 05``.
    """
    if seconds % 60:
        return f"{seconds} s" if seconds < 60 else f"{seconds // 60} min {seconds % 60:02d}"
    minutes = seconds // 60
    return f"{minutes // 60} h {minutes % 60:02d}" if minutes >= 60 else f"{minutes} min"


def _title(key: str, language: str | None, **values: str) -> str:
    return core_i18n.t(f"titles.{key}", language, "training_status", **values)


def _paces(session: dict[str, Any]) -> tuple[float | None, float | None]:
    slow, fast = session["pace_slow"], session["pace_fast"]
    if slow is None or fast is None:
        return None, None
    if round(slow) == round(fast):
        return round(slow) + PACE_MARGIN_S, round(fast) - PACE_MARGIN_S
    return round(slow), round(fast)


def _session_title(session: dict[str, Any], language: str | None) -> str:
    return _title(session["type"], language, reps=str(session["reps"]), rep=duration(session["rep_seconds"]))


def _repeat(session: dict[str, Any]) -> ts_contracts.PlannedRepeat:
    slow, fast = _paces(session)
    rep = ts_contracts.PlannedStep(kind="interval", seconds=session["rep_seconds"], pace_slow=slow, pace_fast=fast)
    if session["reps"] > 1 and session["recovery_seconds"]:
        recovery = ts_contracts.PlannedStep(kind="recovery", seconds=session["recovery_seconds"])
        return ts_contracts.PlannedRepeat(times=session["reps"], steps=[rep, recovery])
    return ts_contracts.PlannedRepeat(times=session["reps"], steps=[rep])


def _quality(day: date, session: dict[str, Any], language: str | None) -> ts_contracts.PlannedRun:
    steps: list[ts_contracts.PlannedStep | ts_contracts.PlannedRepeat] = [
        ts_contracts.PlannedStep(kind="warmup", seconds=session["warmup_seconds"], until_lap=True),
        _repeat(session),
        ts_contracts.PlannedStep(kind="cooldown", seconds=session["cooldown_seconds"]),
    ]
    return ts_contracts.PlannedRun(day=day, kind="quality", name=_session_title(session, language), steps=steps)


def _long_with_blocks(
    day: date, session: dict[str, Any], easy_pace: float, language: str | None
) -> ts_contracts.PlannedRun:
    # The easy end ends on a distance, as an easy long run does: the time the engine left for it, at the easy
    # pace it was counted at, in seconds per kilometre.
    tail_metres = round(session["cooldown_seconds"] / easy_pace * 10) * 100
    steps: list[ts_contracts.PlannedStep | ts_contracts.PlannedRepeat] = [
        ts_contracts.PlannedStep(kind="run", seconds=session["warmup_seconds"]),
        _repeat(session),
        ts_contracts.PlannedStep(kind="run", metres=tail_metres),
    ]
    return ts_contracts.PlannedRun(day=day, kind="long", name=_session_title(session, language), steps=steps)


def planned_run(suggestion: dict[str, Any], day: date, language: str | None) -> ts_contracts.PlannedRun | None:
    """Build the run suggested for a day of the week, named after that day's title in the app.

    The recovery after the last repetition of a repeat is not run. An optional easy day is named an easy run,
    not "easy run or rest": the name becomes that of the run recorded.

    Args:
        suggestion: The ``suggestion`` part of the training status.
        day: The day whose run to build.
        language: The runner's language; one without titles of its own gets the English ones.

    Returns:
        The run, or None when the suggestion has no such day, on a rest, pause or race day and once the day's run
        is recorded.
    """
    planned = next((d for d in suggestion["days"] if date.fromisoformat(str(d["day"])) == day), None)
    if planned is None or planned.get("is_done") or planned["kind"] not in ("easy", "quality", "long"):
        return None
    if planned["kind"] == "quality" and planned["session"]:
        return _quality(day, planned["session"], language)
    if planned["kind"] == "long" and planned["session"]:
        return _long_with_blocks(day, planned["session"], suggestion["paces"]["easy"], language)
    if planned["kind"] == "long" and planned["distance_km"]:
        km = round(planned["distance_km"], 1)
        step = ts_contracts.PlannedStep(kind="run", metres=round(km * 1000))
        return ts_contracts.PlannedRun(day=day, kind="long", name=_title("long", language), steps=[step])
    step = ts_contracts.PlannedStep(kind="run", seconds=planned["minutes"] * 60)
    return ts_contracts.PlannedRun(day=day, kind=planned["kind"], name=_title(planned["kind"], language), steps=[step])
