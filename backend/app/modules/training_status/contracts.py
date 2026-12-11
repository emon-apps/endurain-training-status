"""The day's suggested run and strength session as other modules receive them, independent of any watch or provider."""

from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PlannedStep(BaseModel):
    """One step of a planned run, ended by a duration, a distance or the lap button.

    Attributes:
        kind: What the step is for.
        seconds: Duration of the step; null when it ends on a distance. Its estimated duration when it ends on
            the lap button.
        metres: Distance of the step; null when it ends on a duration.
        pace_slow: Slower end of the target pace, seconds per kilometre; null when run by feel.
        pace_fast: Faster end of the target pace, seconds per kilometre.
        until_lap: Whether the step ends when the runner presses the lap button.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["warmup", "run", "interval", "recovery", "cooldown"]
    seconds: int | None = Field(default=None, gt=0)
    metres: int | None = Field(default=None, gt=0)
    pace_slow: float | None = Field(default=None, gt=0)
    pace_fast: float | None = Field(default=None, gt=0)
    until_lap: bool = False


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
        name: The title the app gives the run, in the runner's language.
        steps: The steps in order.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    day: date
    kind: Literal["easy", "quality", "long"]
    name: str = Field(max_length=80)
    steps: list[PlannedStep | PlannedRepeat]


class PlannedExercise(BaseModel):
    """One exercise of a planned strength session, ended by a duration, or by its reps when it has no duration.

    Attributes:
        category: Category of the exercise in the Garmin Connect catalogue.
        exercise_name: The exercise in that category of the catalogue.
        sets: How many sets are done.
        reps: Repetitions a set stands for; null when a set is held for a time.
        seconds: Duration of a set, on one side; null only in a send request queued with reps alone.
        per_side: Whether a set is done once on each side.
        rest_seconds: Rest after each set but the last, 0 for none.
        note: What the app says beside the dose, in the athlete's language; null when it says nothing.
        setup_seconds: Rest before the exercise, to set it up, 0 for none.
        side_switch_seconds: Rest between the two sides of a set, 0 for none.
        during_rest: The exercise done in the first rests of this one, set up after each of its sets and followed
            by its own rest instead; never more sets than this one. Null for none.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    category: str
    exercise_name: str
    sets: int = Field(gt=0)
    reps: int | None = Field(default=None, gt=0)
    seconds: int | None = Field(default=None, gt=0)
    per_side: bool
    rest_seconds: int = Field(ge=0)
    note: str | None = None
    # Defaulted: a send request waiting in a durable event may carry none of them.
    setup_seconds: int = Field(default=0, ge=0)
    side_switch_seconds: int = Field(default=0, ge=0)
    during_rest: "PlannedExercise | None" = None

    @model_validator(mode="after")
    def _ends(self) -> Self:
        if self.reps is None and self.seconds is None:
            raise ValueError("an exercise ends on a duration or on its reps")
        if self.during_rest is not None and self.during_rest.sets > self.sets:
            raise ValueError("an exercise done in the rests has no more sets than the one it rests in")
        return self


class PlannedStrength(BaseModel):
    """A strength session planned for one day.

    Attributes:
        day: Local date of the session.
        slot: Session A or session B of the week.
        name: The title the app gives the session, in the athlete's language.
        minutes: How long the app says the session lasts.
        exercises: Every exercise of the session, in the order of the page.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    day: date
    slot: Literal["a", "b"]
    name: str = Field(max_length=80)
    minutes: int = Field(gt=0)
    exercises: list[PlannedExercise]


class SessionsToSunday(BaseModel):
    """What the week holds from today to Sunday, as a module that sent its sessions elsewhere needs to read it.

    Attributes:
        today: The day the suggestion was built for.
        planned: Every run and strength session that can still be sent, from today to Sunday.
        run_days_done: The days whose run is recorded.
        strength_done: The strength sessions of the week already done, each with the day it was done.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    today: date
    planned: list[PlannedRun | PlannedStrength]
    run_days_done: list[date]
    strength_done: list[tuple[Literal["a", "b"], date]]
