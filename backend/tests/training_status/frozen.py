"""
Frozen inputs taken from real data, kept out of the repository. Tests that need them are skipped when the
folder is missing. TS_WRITE_EXPECTED=1 rewrites the expected outputs instead of comparing them.
"""

import dataclasses
import functools
import gzip
import json
import math
import os
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pytest

from modules.training_status.engine import analysis, status
from modules.training_status.engine.track import Track
from modules.training_status.service import finite

FOLDER = Path(os.environ.get("TS_FIXTURES", Path(__file__).resolve().parents[3] / "research/audit/fixtures"))
WRITE = bool(os.environ.get("TS_WRITE_EXPECTED"))

needs_fixtures = pytest.mark.skipif(not FOLDER.is_dir(), reason="frozen fixtures not available")


def load_track(activity_id: int) -> tuple[Track, dict]:
    with np.load(FOLDER / f"track_{activity_id}.npz") as data:
        meta = json.loads(str(data["meta"]))
        n = len(data["recorded"])
        loaded = Track(
            start=datetime.fromisoformat(meta["start"]),
            sport=meta["sport"],
            sub_sport=meta["sub_sport"],
            hr_source=meta["hr_source"],
            lat=np.full(n, np.nan),
            lon=np.full(n, np.nan),
            **{name: data[name] for name in ("hr", "speed", "dist", "ele", "cad", "temp", "recorded")},
        )
    return loaded, meta


def as_activity(result: analysis.ActivityAnalysis, day: date, activity_id: int = 1) -> status.Activity:
    """An analysed recording as the status reads it back from the database."""
    known = {f.name for f in dataclasses.fields(status.Activity)}
    values = {key: value for key, value in result.to_dict().items() if key in known}
    return status.Activity(activity_id=activity_id, day=day, name="", **values)


def int_keys(mapping: dict) -> dict:
    return {int(key): value for key, value in mapping.items()}


@functools.cache
def load_status_inputs() -> dict:
    with gzip.open(FOLDER / "status_inputs.json.gz", "rt") as f:
        raw = json.load(f)
    activities = []
    for item in raw["activities"]:
        for name in ("hr_seconds", "gap_seconds", "fast_seconds", "efforts", "effort_hr"):
            item[name] = int_keys(item[name])
        item["day"] = date.fromisoformat(item["day"])
        activities.append(status.Activity(**item))
    health = [status.HealthDay(**{**item, "day": date.fromisoformat(item["day"])}) for item in raw["health"]]
    return {**raw, "today": date.fromisoformat(raw["today"]), "activities": activities, "health": health}


def as_json(value):
    """What the API would send: finite numbers, string keys."""
    return json.loads(json.dumps(finite(value), allow_nan=False, default=lambda v: v.isoformat()))


def differences(expected, actual, path: str = "", rel: float = 1e-6) -> list[str]:
    """Paths where two JSON values differ, numbers compared with a small tolerance."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        out = [f"{path}/{key}: missing" for key in expected.keys() - actual.keys()]
        out += [f"{path}/{key}: unexpected" for key in actual.keys() - expected.keys()]
        for key in expected.keys() & actual.keys():
            out += differences(expected[key], actual[key], f"{path}/{key}", rel)
        return sorted(out)
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return [f"{path}: {len(expected)} items, now {len(actual)}"]
        return [
            d
            for i, (e, a) in enumerate(zip(expected, actual, strict=True))
            for d in differences(e, a, f"{path}/{i}", rel)
        ]
    numbers = (int, float)
    if isinstance(expected, numbers) and isinstance(actual, numbers) and not isinstance(expected, bool):
        return [] if math.isclose(expected, actual, rel_tol=rel, abs_tol=1e-9) else [f"{path}: {expected} now {actual}"]
    return [] if expected == actual else [f"{path}: {expected!r} now {actual!r}"]


def check(name: str, actual) -> None:
    """Compare with the saved output. Any difference has to be explained before the file is rewritten."""
    actual = as_json(actual)
    file = FOLDER / name
    if WRITE:
        file.write_text(json.dumps(actual, indent=1, sort_keys=True))
        return
    found = differences(json.loads(file.read_text()), actual)
    assert not found, f"{len(found)} differences with {name}:\n" + "\n".join(found[:40])
