"""Turn the strength session of a day into the exercises a watch can guide."""

from collections.abc import Collection
from datetime import date
from typing import Any, Literal

import core.i18n as core_i18n
import modules.training_status.contracts as ts_contracts
import modules.training_status.planned_run_utils as ts_planned_run_utils
from modules.training_status import strength

NOTE_SEPARATOR = " · "


def _text(key: str, language: str | None, **values: str) -> str:
    return core_i18n.t(f"strength.{key}", language, "training_status", **values)


def title(slot: Literal["a", "b"], language: str | None) -> str:
    """Return the title the app gives session A or B, in the athlete's language.

    Args:
        slot: Session A or session B.
        language: The athlete's language; one without texts of its own gets the English ones.

    Returns:
        The title.
    """
    return _text(f"titles.{slot}", language)


def _note(item: dict[str, Any], language: str | None) -> str | None:
    parts: list[str] = []
    timed = item["seconds"] is not None
    # A timed set on each side is already one step per side.
    if item["is_per_side"] and not timed:
        parts.append(_text("per_side", language))
    if timed and item["reps"] is not None:
        parts.append(_text("about_reps", language, n=str(item["reps"])))
    if item["reserve"] is not None:
        # The catalogues hold the plural alone: no dose of `strength.DOSES` or `strength.LIGHT_MAIN` keeps one rep.
        parts.append(_text("reserve", language, n=str(item["reserve"])))
    if item["hold_seconds"] is not None:
        parts.append(_text("hold", language, seconds=ts_planned_run_utils.duration(item["hold_seconds"])))
    return NOTE_SEPARATOR.join(parts) or None


def _exercise(
    item: dict[str, Any], equipment: Collection[str], language: str | None, *, first: bool
) -> ts_contracts.PlannedExercise:
    category, exercise_name = strength.garmin_pair(item, equipment)
    during = item["during_rest"]
    return ts_contracts.PlannedExercise(
        category=category,
        exercise_name=exercise_name,
        sets=item["sets"],
        reps=item["reps"],
        seconds=item["seconds"],
        per_side=item["is_per_side"],
        rest_seconds=item["rest_seconds"],
        note=_note(item, language),
        setup_seconds=strength.setup_seconds(first),
        side_switch_seconds=strength.side_switch_seconds(item),
        during_rest=None if during is None else _exercise(during, equipment, language, first=False),
    )


def planned_strength(
    suggestion: dict[str, Any],
    slot: Literal["a", "b"],
    day: date,
    equipment: Collection[str],
    language: str | None,
) -> ts_contracts.PlannedStrength | None:
    """Build a strength session given on a day of the week, named after its title in the app.

    Args:
        suggestion: The ``suggestion`` part of the training status.
        slot: Session A or session B.
        day: The day the session must be given on.
        equipment: The equipment the athlete has, which picks the catalogue exercise of some movements.
        language: The athlete's language; one without texts of its own gets the English ones.

    Returns:
        The session, or None when it is not given this week, is given another day, or is already done.
    """
    session = next((s for s in suggestion["strength"]["sessions"] if s["slot"] == slot), None)
    if session is None or session["is_done"] or date.fromisoformat(str(session["day"])) != day:
        return None
    items = [item for b in session["blocks"] for item in b["exercises"]]
    return ts_contracts.PlannedStrength(
        day=day,
        slot=slot,
        name=title(slot, language),
        minutes=session["minutes"],
        exercises=[_exercise(item, equipment, language, first=i == 0) for i, item in enumerate(items)],
    )
