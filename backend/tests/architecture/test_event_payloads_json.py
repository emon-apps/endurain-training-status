"""Every event payload survives the JSON round trip the outbox and the event bus put it through."""

import datetime
import enum
import importlib
import inspect
import json
import pathlib
import types
import typing
import uuid

import pytest
from jasil.event_versioning import VersionedPayload

import modules.garmin.events as garmin_events
import modules.training_status.contracts as ts_contracts

_MODULES_ROOT = pathlib.Path("app/modules")

_SCALAR_SAMPLES: dict[typing.Any, typing.Any] = {
    bool: True,
    int: 7,
    str: "sample",
    datetime.datetime: datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC),
    datetime.date: datetime.date(2026, 1, 2),
    uuid.UUID: uuid.uuid4(),
    ts_contracts.PlannedRun: ts_contracts.PlannedRun(
        day=datetime.date(2026, 1, 2),
        kind="quality",
        name="Endurain 6x1:30",
        steps=[
            ts_contracts.PlannedStep(kind="warmup", seconds=600, until_lap=True),
            ts_contracts.PlannedRepeat(
                times=6, steps=[ts_contracts.PlannedStep(kind="interval", seconds=90, pace_slow=214, pace_fast=205)]
            ),
        ],
    ),
    ts_contracts.PlannedStrength: ts_contracts.PlannedStrength(
        day=datetime.date(2026, 1, 2),
        slot="b",
        name="Strength B",
        minutes=45,
        exercises=[
            ts_contracts.PlannedExercise(
                category="PLANK", exercise_name="SIDE_PLANK", sets=2, seconds=30, per_side=True, rest_seconds=20
            )
        ],
    ),
}

#: Fields left out of a payload that takes exactly one of two: the other one is sampled.
_ONE_OF: dict[str, set[str]] = {"modules.garmin.events.WorkoutSendRequestedPayload": {"run"}}


def _payload_classes() -> list[type[VersionedPayload]]:
    """
    Return every payload class defined in a ``modules.*.events`` module.

    Returns:
        The payload classes, sorted by dotted name.
    """
    classes: dict[str, type[VersionedPayload]] = {}
    for path in sorted(_MODULES_ROOT.rglob("events.py")):
        name = ".".join(path.relative_to(_MODULES_ROOT.parent).with_suffix("").parts)
        module = importlib.import_module(name)
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if issubclass(cls, VersionedPayload) and cls is not VersionedPayload and cls.__module__ == name:
                classes[f"{cls.__module__}.{cls.__qualname__}"] = cls
    return [classes[name] for name in sorted(classes)]


def _sample(annotation: typing.Any) -> typing.Any:
    """
    Build a sample value for a field annotation.

    Args:
        annotation: The field's type annotation.

    Returns:
        A value that validates against the annotation.

    Raises:
        AssertionError: When the annotation is not covered, so a new payload type extends this table.
    """
    origin = typing.get_origin(annotation)
    if origin in (typing.Union, types.UnionType):
        members = [arg for arg in typing.get_args(annotation) if arg is not type(None)]
        return _sample(members[0])
    if origin is list:
        return [_sample(typing.get_args(annotation)[0])]
    if inspect.isclass(annotation) and issubclass(annotation, enum.Enum):
        return next(iter(annotation))
    if annotation in _SCALAR_SAMPLES:
        return _SCALAR_SAMPLES[annotation]
    raise AssertionError(f"no sample value for the payload annotation {annotation!r}; extend _SCALAR_SAMPLES")


def test_payload_classes_are_discovered() -> None:
    """The discovery finds the payloads, so an empty parametrization cannot pass silently."""
    assert len(_payload_classes()) > 0


@pytest.mark.parametrize("cls", _payload_classes(), ids=lambda cls: f"{cls.__module__}.{cls.__qualname__}")
def test_payload_round_trips_through_json(cls: type[VersionedPayload]) -> None:
    """A payload dumps in JSON mode, serialises with ``json.dumps`` and validates back to an equal instance."""
    left_out = _ONE_OF.get(f"{cls.__module__}.{cls.__qualname__}", set())
    values = {name: _sample(field.annotation) for name, field in cls.model_fields.items() if name not in left_out}
    instance = cls(**values)
    encoded = json.dumps(instance.model_dump(mode="json"))
    assert cls.model_validate(json.loads(encoded)) == instance


def test_a_run_queued_before_steps_could_end_on_the_lap_button_still_reads() -> None:
    """A payload whose steps carry no ``until_lap`` validates, each step ending as it did."""
    old = {
        "user_id": str(uuid.uuid4()),
        "job_id": str(uuid.uuid4()),
        "run": {
            "day": "2026-01-02",
            "kind": "quality",
            "name": "Endurain 6x1:30",
            "steps": [{"kind": "warmup", "seconds": 600}, {"kind": "cooldown", "seconds": 600}],
        },
    }

    payload = garmin_events.WorkoutSendRequestedPayload.model_validate(old)

    assert payload.run is not None
    assert [step.until_lap for step in payload.run.steps] == [False, False]
