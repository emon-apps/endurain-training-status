"""Turn the day's strength session into the exercises a watch can guide."""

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


def _note(item: dict[str, Any], language: str | None) -> str | None:
    parts: list[str] = []
    if item["is_per_side"]:
        parts.append(_text("per_side", language))
    if item["reserve"] is not None:
        # The catalogues hold the plural alone: no dose of `strength.DOSES` or `strength.LIGHT_MAIN` keeps one rep.
        parts.append(_text("reserve", language, n=str(item["reserve"])))
    if item["hold_seconds"] is not None:
        parts.append(_text("hold", language, seconds=ts_planned_run_utils.duration(item["hold_seconds"])))
    return NOTE_SEPARATOR.join(parts) or None


def _exercise(item: dict[str, Any], equipment: Collection[str], language: str | None) -> ts_contracts.PlannedExercise:
    category, exercise_name = strength.garmin_pair(item, equipment)
    return ts_contracts.PlannedExercise(
        category=category,
        exercise_name=exercise_name,
        sets=item["sets"],
        reps=item["reps"],
        seconds=item["seconds"],
        per_side=item["is_per_side"],
        rest_seconds=item["rest_seconds"],
        note=_note(item, language),
    )


def planned_strength(
    suggestion: dict[str, Any], slot: Literal["a", "b"], equipment: Collection[str], language: str | None
) -> ts_contracts.PlannedStrength | None:
    """Build a strength session given on the suggestion's own day, named after its title in the app.

    Args:
        suggestion: The ``suggestion`` part of the training status.
        slot: Session A or session B.
        equipment: The equipment the athlete has, which picks the catalogue exercise of some movements.
        language: The athlete's language; one without texts of its own gets the English ones.

    Returns:
        The session, or None when it is not given this week, is given another day, or is already done.
    """
    session = next((s for s in suggestion["strength"]["sessions"] if s["slot"] == slot), None)
    if session is None or session["is_done"]:
        return None
    day = date.fromisoformat(str(session["day"]))
    if day != date.fromisoformat(str(suggestion["day"])):
        return None
    return ts_contracts.PlannedStrength(
        day=day,
        slot=slot,
        name=_text(f"titles.{slot}", language),
        minutes=session["minutes"],
        exercises=[_exercise(item, equipment, language) for b in session["blocks"] for item in b["exercises"]],
    )
