"""A past week beside what was suggested on its Monday."""

from collections.abc import Collection, Mapping
from datetime import date
from typing import Any

from . import suggest


def review(
    monday_row: Mapping[str, Any] | None, days: list[suggest.Day], paused: Collection[date]
) -> dict[str, Any] | None:
    """Kilometres, sessions and longest run of a past week, each as run and as its Monday suggested.

    Args:
        monday_row: The suggestion kept on the Monday, as the route sent it; None when none was kept.
        days: The seven days of the week, Monday first, as `suggest.gather` reads them.
        paused: Days of the declared pauses, including those declared after the Monday.

    Returns:
        `km`, `sessions` and `longest_km`, each a `planned` and `done` pair; `longest_km` is None when the
        Monday offered no long run. None when the Monday kept no suggestion, kept a pause, or the week was
        mostly paused.
    """
    if monday_row is None or suggest.mostly_paused(days[0].day, paused):
        return None
    planned_km = monday_row["week"].get("projected_km")
    if planned_km is None:
        return None
    planned = {date.fromisoformat(d["day"]): d for d in monday_row["days"]}
    races = {day for day, d in planned.items() if d["kind"] == "race"}
    long_km = next((d["distance_km"] for d in planned.values() if d["kind"] == "long"), None)
    counted = [d for d in days if d.day not in races]
    longest = max(counted, key=lambda d: d.longest_km)
    # The long run often holds blocks that make its day `hard`; once run, it is the long run, not a session.
    long_run = longest if long_km is not None and longest.longest_km >= suggest.LONG_DONE_SHARE * long_km else None
    return {
        "km": {"planned": planned_km, "done": sum(d.run_km for d in days)},
        "sessions": {
            "planned": sum(1 for d in planned.values() if d["kind"] == "quality"),
            "done": sum(1 for d in counted if d.hard and d is not long_run),
        },
        "longest_km": None if long_km is None else {"planned": long_km, "done": longest.longest_km},
    }
