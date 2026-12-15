"""The weeks after this one, as the suggestion would give them if every day were run as proposed.

Each Monday is planned by `suggest.plan` itself, on the history carried forward with every day before it taken
as run as proposed. Left empty, the days ahead would read to `plan` as a stop, as weeks without load and as
weekdays no longer run.
"""

from dataclasses import replace
from datetime import date, timedelta
from typing import Any

from .suggest import SESSION_HIGH, Day, Suggestion, View, describe, monday, plan, recorded_goal_main

AHEAD_WEEKS = 4  # asked for by the maintainer on 2026-11-30


def as_done(s: Suggestion) -> Day:
    """The day a suggestion leaves behind once run as proposed; one rest would do as well leaves nothing.

    A race day's suggestion already carries the race's load and the goal's distance.
    """
    if s.optional or s.kind in ("rest", "pause"):
        return Day(s.day)
    km = s.km or 0.0
    # A long run stays out of the sessions even with blocks: `plan` already counts its blocks in its load.
    high = SESSION_HIGH if s.kind == "quality" else 0.0
    return Day(s.day, s.load, high, 0.0, s.minutes, s.load, km, km, s.minutes)


def project(
    view: View, week: dict[date, Suggestion], ran: Day | None, weeks: int
) -> list[tuple[dict[date, Suggestion], dict[str, Any]]]:
    """The suggestions and figures `plan` gives each of a number of Mondays after this morning.

    Args:
        view: This morning.
        week: What `plan` gave this morning, from today to Sunday.
        ran: What was recorded today, if anything; a run stands for today's suggestion.
        weeks: How many weeks after this one.

    Returns:
        One pair of suggestions by day and figures of the week for each week ahead; none during a pause.
    """
    if view.day in view.paused:
        return []
    days = dict(view.days)
    mains = dict(view.recorded_goal_mains)

    def record(suggestions: dict[date, Suggestion]) -> None:
        mains.update((d, main) for d, s in suggestions.items() if (main := recorded_goal_main(describe(s))) is not None)

    for d, s in week.items():
        days[d] = ran if d == view.day and ran is not None and ran.ran else as_done(s)
    record(week)
    out = []
    for k in range(1, weeks + 1):
        start = monday(view.day) + timedelta(weeks=k)
        # Signs and moves belong to this morning and this week; what is unknown ahead is taken as clear.
        suggestions, info = plan(
            replace(
                view,
                day=start,
                days=dict(days),
                signals=[],
                held=[],
                monday_signals=[],
                moves={},
                recorded_goal_mains=dict(mains),
            )
        )
        days.update((d, as_done(s)) for d, s in suggestions.items())
        record(suggestions)
        out.append((suggestions, info))
    return out
