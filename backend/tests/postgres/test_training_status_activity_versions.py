"""Every run the status shows carries the version of its flags, read with them from its row, on real PostgreSQL.

The engine does not know the versions; the service adds them after it. A run shown without one would leave the
client nothing but version 0 to send, and every flag of that run would be refused.
"""

import dataclasses
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any, get_args
from unittest.mock import patch

import pytest
from pydantic import BaseModel
from sqlalchemy import insert, update

import modules.activities.activity.contracts as activity_contracts
import modules.activities.activity.crud as activity_crud
import modules.training_status.models as ts_models
import modules.training_status.schema as ts_schema
import modules.training_status.service as ts_service
from modules.training_status import analysis, status
from tests._helpers.db import ensure_user
from tests.training_status.helpers import activity, steady_history

_USER = uuid.UUID(int=51)
_PRIVACY_FLAGS = (
    "hide_start_time",
    "hide_location",
    "hide_map",
    "hide_hr",
    "hide_power",
    "hide_cadence",
    "hide_elevation",
    "hide_speed",
    "hide_pace",
    "hide_laps",
    "hide_workout_sets_steps",
    "hide_gear",
)


@pytest.fixture(autouse=True)
def _no_kept_status():
    yield
    for state in (ts_service._cache, ts_service._summaries, ts_service._context, ts_service._building):
        state.pop(_USER, None)


def _history(today: date) -> list[status.Activity]:
    """Steady running with a session that sets the level, a faster run kept out of the efforts and a race."""
    earlier = [activity(today - timedelta(days=101 + 2 * i), 900 + i, efforts={720: 4.0}) for i in range(11)]
    session = activity(today - timedelta(days=3), 999, efforts={720: 4.6, 1200: 4.4, 120: 6.0})
    kept_out = activity(today - timedelta(days=5), 998, efforts={720: 4.8}, ignored=True)
    race = activity(today - timedelta(days=40), 997, minutes=60, distance=10000.0, is_race=True)
    return [*steady_history(today=today), *earlier, session, kept_out, race]


@pytest.fixture
def athlete(pg_factory) -> Iterator[tuple[list[status.Activity], dict[uuid.UUID, int]]]:
    """The history stored as runs of the athlete, each analysis at a version of its own."""
    ensure_user(pg_factory, _USER)
    today = date.today()
    history = _history(today)
    stored = []
    with pg_factory() as db:
        for n, run in enumerate(history):
            # apart, so that two runs of a day are not taken for duplicates
            start = datetime(run.day.year, run.day.month, run.day.day, 6, tzinfo=UTC) + timedelta(minutes=n)
            created = activity_crud.create_activity(
                activity_contracts.ActivityCore(
                    user_id=_USER,
                    name=run.name,
                    distance=round(run.distance),
                    activity_type=1,
                    start_time=start.isoformat(),
                    end_time=(start + timedelta(minutes=run.minutes)).isoformat(),
                    timezone="UTC",
                    total_elapsed_time=run.minutes * 60,
                    total_timer_time=run.minutes * 60,
                    visibility=0,
                    **{flag: False for flag in _PRIVACY_FLAGS},
                ),
                db,
            )
            assert created.id is not None
            stored.append((dataclasses.replace(run, activity_id=created.id), 2 + n))
        db.execute(
            insert(ts_models.TrainingStatusActivity),
            [
                {
                    "activity_id": run.activity_id,
                    "user_id": _USER,
                    "engine_version": analysis.ENGINE_VERSION,
                    "analysed_at": datetime.now(UTC),
                    "day": run.day,
                    "sport": run.sport,
                    "hr_source": run.hr_source,
                    "minutes": run.minutes,
                    "moving_seconds": run.moving_seconds,
                    "distance": run.distance,
                    "ascent": run.ascent,
                    "hr_score": run.hr_score,
                    "speed_score": run.speed_score,
                    "gap_factor": run.gap_factor,
                    "sub_sport": run.sub_sport,
                    "is_race": run.is_race,
                    "ignore_effort": run.ignored,
                    # what the engine reads of a run beyond its columns, as the analysis stores it
                    "details": {
                        "stopped_share": run.stopped_share,
                        "hr_seconds": run.hr_seconds,
                        "gap_seconds": run.gap_seconds,
                        "efforts": run.efforts,
                        "effort_hr": run.effort_hr,
                        "blocks": run.blocks,
                    },
                }
                for run, _ in stored
            ],
        )
        # the ORM inserts every row at version 1; set apart afterwards, the way only a bulk UPDATE can
        analysis_row = ts_models.TrainingStatusActivity
        for run, version in stored:
            db.execute(update(analysis_row).where(analysis_row.activity_id == run.activity_id).values(version=version))
        db.commit()
    runs = [run for run, _ in stored]
    # the original files are not read: the runs have no recording
    with patch.object(ts_service, "fit_index", lambda: {}):
        yield runs, {run.activity_id: version for run, version in stored}


def _model_types(annotation: Any) -> Iterator[type[BaseModel]]:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        yield annotation
    for argument in get_args(annotation):
        yield from _model_types(argument)


def _summary_positions(
    model: type[BaseModel], path: str = "", within: frozenset[type[BaseModel]] = frozenset()
) -> set[str]:
    """The fields of a schema typed with ``ActivitySummary`` or one of its children, at any depth.

    A model nested in itself, as `StrengthExercise.during_rest`, is walked once: its fields hold nothing more
    the second time.
    """
    out = set()
    walked = within | {model}
    for name, field in model.model_fields.items():
        for kind in _model_types(field.annotation):
            if issubclass(kind, ts_schema.ActivitySummary):
                out.add(path + name)
            elif kind not in walked:
                out |= _summary_positions(kind, f"{path}{name}.", walked)
    return out


def _summaries_in(value: Any, path: str = "") -> Iterator[tuple[str, ts_schema.ActivitySummary]]:
    """Every ``ActivitySummary`` of a validated model, by type, with the field it was found in."""
    if isinstance(value, ts_schema.ActivitySummary):
        yield path, value
    elif isinstance(value, BaseModel):
        for name in type(value).model_fields:
            yield from _summaries_in(getattr(value, name), f"{path}.{name}" if path else name)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _summaries_in(item, path)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _summaries_in(item, path)


def _unversioned(summaries: list[ts_schema.ActivitySummary], versions: dict[uuid.UUID, int]) -> list[str]:
    return [
        f"{s.name}: {s.version if 'version' in s.model_fields_set else 'no version'}, stored {versions[s.activity_id]}"
        for s in summaries
        if "version" not in s.model_fields_set or s.version != versions[s.activity_id]
    ]


def test_every_run_of_the_status_carries_the_version_of_its_row(pg_factory, athlete):
    _, versions = athlete
    with pg_factory() as db:
        built = ts_schema.TrainingStatus.model_validate(ts_service.build_status(_USER, db))

    found = list(_summaries_in(built))
    by_position: dict[str, list[ts_schema.ActivitySummary]] = {}
    for position, summary in found:
        by_position.setdefault(position, []).append(summary)

    # an empty position would prove nothing: each one the schema has is filled here
    assert set(by_position) == _summary_positions(ts_schema.TrainingStatus)
    assert {position: _unversioned(summaries, versions) for position, summaries in by_position.items()} == {
        position: [] for position in by_position
    }


def test_the_runs_found_by_a_search_and_the_detail_of_a_run_carry_the_version_of_their_row(pg_factory, athlete):
    runs, versions = athlete
    session = next(run for run in runs if run.name == "run 999")
    with pg_factory() as db:
        found = ts_service.search_runs(_USER, db, page_number=1, num_records=len(runs))
        detail = ts_service.activity_detail(_USER, session.activity_id, db)

    assert len(found.items) == len(runs)
    assert _unversioned(found.items, versions) == []
    assert detail is not None
    assert _unversioned([ts_schema.ActivityDetail.model_validate(detail)], versions) == []


def test_a_flag_written_while_the_status_is_computed_is_shown_with_the_version_it_had(pg_factory, athlete):
    """The flag and its version come from one read: an older flag never goes out with the newer version."""
    runs, versions = athlete
    session = next(run for run in runs if run.name == "run 999")
    compute = ts_service.compute_status

    def written_meanwhile(*args: Any, **kwargs: Any) -> Any:
        with pg_factory() as other:
            ts_service.set_race_flag(
                _USER,
                session.activity_id,
                ts_schema.RaceFlag(is_race=True),
                other,
                if_match=f'"{versions[session.activity_id]}"',
            )
        return compute(*args, **kwargs)

    with patch.object(ts_service, "compute_status", written_meanwhile), pg_factory() as db:
        built = ts_schema.TrainingStatus.model_validate(ts_service.build_status(_USER, db))

    shown = [s for _, s in _summaries_in(built) if s.activity_id == session.activity_id]
    assert shown
    assert {(s.is_race, s.version) for s in shown} == {(None, versions[session.activity_id])}
    kept = ts_service._summaries[_USER][session.activity_id]
    assert (kept["is_race"], kept["version"]) == (None, versions[session.activity_id])
