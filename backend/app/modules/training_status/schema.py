import uuid
from datetime import date as datetime_date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class FatigueRating(BaseModel):
    date: datetime_date
    rating: int | None = Field(default=None, ge=1, le=5, description="1 (fresh) to 5 (exhausted), null to clear")


class Settings(BaseModel):
    easy_hr: int | None = Field(
        default=None, ge=80, le=220, description="Heart rate up to which talking stays easy, null to clear"
    )


class RaceFlag(BaseModel):
    is_race: bool | None = Field(default=None, description="True, False, or null to let the engine decide")


class EffortFlag(BaseModel):
    ignored: bool = Field(description="True to keep this run out of the reference efforts")


class RaceFlagResult(BaseModel):
    activity_id: uuid.UUID | int
    is_race: bool | None


class EffortFlagResult(BaseModel):
    activity_id: uuid.UUID | int
    ignored: bool


# What GET /training_status sends. frontend/src/features/trainingStatus/types.ts mirrors these models.

StatusCode = Literal[
    "insufficient_data",
    "possible_illness",
    "detraining",
    "paused",
    "returning",
    "strain_signals",
    "recovery",
    "productive",
    "building",
    "easing",
    "maintaining",
]
LoadMethod = Literal["strap", "optical", "repaired", "pace", "typical"]


class StatusRules(BaseModel):
    load_high: float
    load_low: float
    load_very_low: float
    very_low_days: int
    trend_up: float
    trend_down: float
    idle_days: int
    break_days: int
    hold_days: int
    sleep_deficit_minutes: int
    fatigue_high: int


class StatusBasis(BaseModel):
    day: datetime_date
    long_change: float
    short_ratio: float


class StatusLabel(BaseModel):
    code: StatusCode
    reasons: list[str]
    confidence: Literal["low", "medium", "high"]
    caution: bool
    tone: Literal["ok", "watch", "alert"]
    # The rest is absent while there is too little data for a status.
    rules: StatusRules | None = None
    long_change: float | None = None
    short_ratio: float | None = None
    level_change: float | None = None
    basis: StatusBasis | None = None


class Athlete(BaseModel):
    hr_max: float
    hr_max_source: Literal["profile", "age", "default"]
    hr_max_observed: float | None
    hr_max_exceeded: bool
    hr_rest: float
    hr_rest_measured: bool


class LoadDay(BaseModel):
    day: datetime_date
    load: float
    estimated: float
    short: float
    long: float
    long_low: float
    long_high: float


class LongRunSpike(BaseModel):
    activity_id: uuid.UUID | int
    day: datetime_date
    distance: float
    previous_longest: float


class SpikeRule(BaseModel):
    ratio: float
    days: int


class Load(BaseModel):
    days: list[LoadDay]
    week: float
    previous_weeks: list[float]
    previous_mean: float | None
    monotony: float | None
    estimated_share_28d: float
    long_run_spikes: list[LongRunSpike]
    spike_rule: SpikeRule
    weekly_km: float
    uncertainty: dict[LoadMethod, float]


class DataFlag(BaseModel):
    channel: Literal["hr", "speed"]
    name: str
    seconds: int


class ActivitySummary(BaseModel):
    activity_id: uuid.UUID | int
    day: datetime_date
    name: str
    sport: str
    sub_sport: str
    minutes: float
    distance: float
    ascent: float
    load: float
    method: LoadMethod
    uncertainty: float
    hr_source: Literal["strap", "optical", "none"]
    hr_score: float
    speed_score: float
    flags: list[DataFlag]
    hard: bool
    race: bool
    is_race: bool | None
    ignored: bool
    low: float
    high: float
    fast_seconds: float
    fast_metres: float


class ReferenceEffort(ActivitySummary):
    effort_seconds: float
    effort_pace: float


class KeySession(BaseModel):
    activity_id: uuid.UUID | int
    day: datetime_date
    name: str
    effort_seconds: float
    effort_pace: float
    worth_5k: float
    sets_level: bool


class RacePrediction(BaseModel):
    seconds: float
    low: float
    high: float
    pace: float


RaceKey = Literal["5k", "10k", "half", "marathon"]


class PredictionPoint(BaseModel):
    day: datetime_date
    low: dict[RaceKey, float]
    high: dict[RaceKey, float]
    ran: dict[RaceKey, float] = Field(default_factory=dict, description="Times run in confirmed races that day")
    five_km: float = Field(alias="5k")
    ten_km: float = Field(alias="10k")
    half: float
    marathon: float


class Accuracy(BaseModel):
    races: int
    mean_error: float | None
    too_slow: int


class MarathonBasis(BaseModel):
    supported: bool
    readiness: float = Field(description="How far the training supports a marathon, from 0 to 1")
    cost: float = Field(description="Share of the time the lack of marathon training adds to the athlete's own curve")
    parts: dict[str, float]
    weekly_km: float
    longest_run_km: float


class Predictions(BaseModel):
    gamma: float
    gamma_personal: bool
    level_sd: float
    reference_age_days: int | None
    reference_fresh: bool
    accuracy: Accuracy
    evidence_day: datetime_date | None
    reference: ReferenceEffort | None
    key_sessions: list[KeySession]
    ignored: list[ActivitySummary]
    standard_tolerance: float
    races: dict[RaceKey, RacePrediction]
    marathon: MarathonBasis
    history: list[PredictionPoint]


class SustainedPace(BaseModel):
    pace: float
    pace_low: float
    pace_high: float
    hr: float


class SustainedPoint(BaseModel):
    day: datetime_date
    half_hour: float = Field(alias="30")
    hour: float = Field(alias="60")
    hour_low: float = Field(alias="60_low")
    hour_high: float = Field(alias="60_high")


class LevelVerdict(BaseModel):
    code: Literal["uncertain", "rising", "stable"]
    weeks: int | None


class IndexPoint(BaseModel):
    day: datetime_date
    pace: float
    pace_low: float
    pace_high: float
    runs: int


class Fitness(BaseModel):
    thresholds: dict[Literal["30", "60"], SustainedPace]
    threshold_history: list[SustainedPoint]
    fraction: float
    index_hr: float
    verdict: LevelVerdict
    index: list[IndexPoint]


class BalanceSessions(BaseModel):
    low: int
    high: int
    anaerobic: int


class BalanceShare(BaseModel):
    value: float
    share: float | None
    share_low: float | None
    share_high: float | None


class FastWork(BaseModel):
    minutes: float | None
    usual_minutes: float | None
    plain_minutes: float | None
    usual_weeks: int | None


class BalanceParts(BaseModel):
    low: BalanceShare
    high: BalanceShare
    fast: FastWork


class Balance(BaseModel):
    days: int
    total: float
    other_share: float
    sessions: BalanceSessions
    parts: BalanceParts
    easy_hr: float
    easy_hr_entered: bool
    easy_hr_given: float | None
    easy_hr_margin: float
    fast_min_seconds: int
    critical_pace: float | None
    fast_full_pace: float | None
    verdict: Literal["mostly_easy", "mixed", "much_sustained"] | None


class IntensityThresholds(BaseModel):
    lt1_hr: float
    lt1_entered: bool
    lt2_hr: float
    lt2_personal: bool
    lt2_speed: float | None
    hr_rest: float
    hr_rest_measured: bool
    hr_max: float


class IntensitySessions(BaseModel):
    easy: int
    threshold: int
    hard: int


class IntensityWindow(BaseModel):
    weeks: int
    seconds: tuple[float, float, float]
    share: tuple[float, float, float]
    sessions: IntensitySessions


class Intensity(BaseModel):
    thresholds: IntensityThresholds
    four_weeks: IntensityWindow
    twelve_weeks: IntensityWindow


class HrvMarker(BaseModel):
    recent: float
    low: float | None
    high: float | None
    below: bool
    above: bool
    nights: int


class RestingMarker(BaseModel):
    recent: float
    baseline: float
    sd: float
    nights: int
    acute: bool
    elevated: bool


class SleepMarker(BaseModel):
    recent: float
    baseline: float
    nights: int
    short: bool
    below_usual: bool
    short_hours: float


class FatigueMarker(BaseModel):
    recent: float
    today: int | None
    days: int
    high: bool


class SeriesPoint(BaseModel):
    day: datetime_date
    value: float
    # Usual range of that night, on the HRV series only.
    low: float | None = None
    high: float | None = None


class RecoverySeries(BaseModel):
    hrv: list[SeriesPoint]
    resting_hr: list[SeriesPoint]
    sleep: list[SeriesPoint]
    fatigue: list[SeriesPoint]


class Recovery(BaseModel):
    hrv: HrvMarker | None
    resting_hr: RestingMarker | None
    sleep: SleepMarker | None
    fatigue: FatigueMarker | None
    unusual: list[Literal["hrv", "resting_hr", "sleep", "fatigue"]]
    tracked: int
    series: RecoverySeries


class Quality(BaseModel):
    hr_sources: dict[str, int]
    load_methods: dict[str, int]
    short_gap_seconds: int
    max_invalid_share: float
    steep_grade: float


SuggestionSignal = Literal["hrv_below", "resting_hr_elevated", "sleep_below_usual", "possible_illness", "unusual_night"]


class SuggestionReason(BaseModel):
    """Why a day is what it is. Only the fields its code needs are present."""

    code: Literal[
        "paused",
        "restart",
        "after_recover",
        "after_big",
        "signals",
        "day_after_signals",
        "block_main",
        "block_upkeep",
        "after_session",
        "long_basis",
        "long_shortened",
        "long_halved",
        "long_done",
        "or_long_run",
        "rare_day",
        "possible_illness",
        "moved",
        "preferred_day",
        "move_blocked",
        "back_to_back",
        "preferred_unavailable",
        "after_long",
        "rating_more_work",
        "rating_less_work",
        "rating_longer",
        "rating_shorter",
    ]
    signals: list[SuggestionSignal] | None = None
    day: datetime_date | None = None
    easy_days: int | None = None
    days_off: int | None = None
    block: str | None = None
    recent_km: float | None = None
    cap_km: float | None = None
    share: float | None = None


class SuggestedSession(BaseModel):
    type: Literal["threshold", "vo2max", "hills"]
    main: bool = Field(description="The session of the block, as opposed to the upkeep of the other quality")
    reps: int
    rep_seconds: int
    recovery_seconds: int | None = Field(description="On a hill, the jog back down")
    pace_slow: float | None = Field(description="Seconds per kilometre; null when the session is run by feel")
    pace_fast: float | None
    warmup_seconds: int
    cooldown_seconds: int
    seconds: int = Field(description="Warm-up, repetitions with their recoveries and cool-down")


class SuggestedDay(BaseModel):
    day: datetime_date
    is_done: bool = Field(description="A run was recorded on this day, which can only be today")
    kind: Literal["rest", "easy", "quality", "long", "pause"]
    minutes: int
    load: int
    optional: bool = Field(description="Rest would do as well; not counted in the week")
    session: SuggestedSession | None
    distance_km: float | None
    km: float | None = Field(description="Estimated at the athlete's easy pace; null during a pause")
    reasons: list[SuggestionReason]


class SuggestionWeekReason(BaseModel):
    code: Literal["light_signals", "light_full_weeks", "usual", "gradual_return"]
    signals: list[SuggestionSignal] | None = None
    usual: float | None = None
    raised: float | None = None
    best_recent: float | None = None


class SuggestionDoneDay(BaseModel):
    """What was recorded on a day of the week already behind."""

    day: datetime_date
    load: int
    minutes: int
    km: float
    hard: bool = Field(description="Whether the day counts as a session")


class SuggestionWeek(BaseModel):
    """Figures of the week. Only the start and the days behind are present during a declared pause."""

    start: datetime_date
    done_days: list[SuggestionDoneDay] = Field(description="Each day of the week before today")
    target: float | None = None
    target_why: SuggestionWeekReason | None = None
    block: Literal["threshold", "vo2max", "hills"] | None = None
    block_week: int | None = None
    done: float | None = None
    projected: float | None = None
    projected_km: float | None = None
    long_km: float | None = None
    mode: Literal["normal", "light", "restart"] | None = None


class SuggestionDone(BaseModel):
    load: int
    minutes: int
    km: float
    hard: bool


class SuggestionPaces(BaseModel):
    """Seconds per kilometre."""

    threshold: float
    vo2max_slow: float
    vo2max_fast: float
    easy: float = Field(description="Median of the easy runs of the last eight weeks")


SessionRole = Literal["main", "upkeep", "long"]


class SessionDays(BaseModel):
    """The weekday the athlete prefers for each kind of session, 0 for Monday to 6 for Sunday, null for none."""

    model_config = ConfigDict(extra="forbid")

    vo2max: int | None = Field(default=None, ge=0, le=6, description="Preferred weekday of the VMA sessions")
    threshold: int | None = Field(default=None, ge=0, le=6, description="Preferred weekday of the threshold sessions")
    hills: int | None = Field(default=None, ge=0, le=6, description="Preferred weekday of the hill sessions")


class SessionDaysRead(SessionDays):
    """The preferred session days as stored, with their version."""

    model_config = ConfigDict(extra="ignore")

    version: int = Field(ge=0, description="0 until the days are first saved; also sent as the ETag")


class MoveCreate(BaseModel):
    """A session of this week to run on another day."""

    model_config = ConfigDict(extra="forbid")

    role: SessionRole = Field(description="The block's session, the upkeep session or the long run")
    day: datetime_date = Field(description="A day from today to Sunday of this week")


class Move(BaseModel):
    """A session moved to another day of this week."""

    id: uuid.UUID
    role: SessionRole
    day: datetime_date


class Suggestion(BaseModel):
    """What to run today and until Sunday, from what was recorded before today."""

    day: datetime_date
    signals: list[SuggestionSignal]
    held: list[SuggestionSignal] = Field(description="Yesterday's night signals, when this morning is clear")
    week: SuggestionWeek
    days: list[SuggestedDay]
    done_today: SuggestionDone | None
    paces: SuggestionPaces
    moves: list[Move] = Field(default_factory=list, description="Sessions moved this week, at most one per role")


class Pause(BaseModel):
    """A break from running declared by the athlete. It ends by hand or on the eve of the next run."""

    id: uuid.UUID
    first_day: datetime_date
    last_day: datetime_date | None = Field(description="Null while the pause lasts")


class TrainingStatus(BaseModel):
    generated_at: str
    activities_total: int
    activities_pending: int
    analysing: bool
    engine_version: int
    status: StatusLabel
    # The rest is absent while there is no activity or the analysis is still running.
    athlete: Athlete | None = None
    load: Load | None = None
    predictions: Predictions | None = None
    fitness: Fitness | None = None
    balance: Balance | None = None
    intensity: Intensity | None = None
    recovery: Recovery | None = None
    quality: Quality | None = None
    races: list[ActivitySummary] | None = None
    activities: list[ActivitySummary] | None = None
    suggestion: Suggestion | None = None
    # Present while a declared pause lasts.
    pause: Pause | None = None


class FastBout(BaseModel):
    start: int
    seconds: int
    mean_speed: float
    max_speed: float
    metres: float
    cadence: float | None
    max_hr: float | None


class ActivityDetail(ActivitySummary):
    critical_pace: float
    fast_min_seconds: int
    bouts: list[FastBout]


class LapLabel(BaseModel):
    lap_id: uuid.UUID | int
    flat_pace: float | None
    fast: bool


class LapLabels(BaseModel):
    fast_pace: float | None
    laps: list[LapLabel]
