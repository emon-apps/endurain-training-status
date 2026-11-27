"""The day's suggested run as other modules receive it, independent of any watch or provider."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PlannedStep(BaseModel):
    """One step of a planned run, ended by a duration or a distance.

    Attributes:
        kind: What the step is for.
        seconds: Duration of the step; null when it ends on a distance.
        metres: Distance of the step; null when it ends on a duration.
        pace_slow: Slower end of the target pace, seconds per kilometre; null when run by feel.
        pace_fast: Faster end of the target pace, seconds per kilometre.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["warmup", "run", "interval", "recovery", "cooldown"]
    seconds: int | None = Field(default=None, gt=0)
    metres: int | None = Field(default=None, gt=0)
    pace_slow: float | None = Field(default=None, gt=0)
    pace_fast: float | None = Field(default=None, gt=0)


class PlannedRepeat(BaseModel):
    """Steps run several times in a row.

    Attributes:
        times: How many times the steps are run.
        steps: The steps of one repetition.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    times: int = Field(gt=0)
    steps: list[PlannedStep]


class PlannedRun(BaseModel):
    """A run planned for one day.

    Attributes:
        day: Local date of the run.
        kind: Easy run, quality session or long run.
        name: Short name made of figures only, so it reads in any language.
        steps: The steps in order.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    day: date
    kind: Literal["easy", "quality", "long"]
    name: str = Field(max_length=80)
    steps: list[PlannedStep | PlannedRepeat]
