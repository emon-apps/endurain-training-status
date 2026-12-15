"""Requests and responses of the training status."""

import uuid
from datetime import date as datetime_date
from typing import Annotated, Literal, Self, get_args

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    ValidationInfo,
    field_validator,
    model_validator,
)

import core.pagination as core_pagination
from modules.training_status import predict, suggest


class FatigueLevel(BaseModel):
    """How tired the athlete felt, as a day's rating is written; the day is in the path.

    Attributes:
        rating: 1 (fresh) to 5 (exhausted); null clears the rating.
    """

    model_config = ConfigDict(extra="forbid")

    rating: int | None = Field(ge=1, le=5, description="1 (fresh) to 5 (exhausted), null to clear")


class FatigueRating(FatigueLevel):
    """How tired the athlete felt on a day.

    Attributes:
        date: Day rated.
    """

    date: datetime_date


class FatigueRatingRead(FatigueRating):
    """A day's rating as stored, with its version.

    Attributes:
        version: 0 while the day was never rated; also sent as the ETag.
    """

    model_config = ConfigDict(extra="ignore")

    version: int = Field(ge=0, description="0 while the day was never rated; also sent as the ETag")


class Settings(BaseModel):
    """What the athlete tells the module about themselves.

    Attributes:
        easy_hr: Heart rate up to which talking stays easy; null clears it.
    """

    model_config = ConfigDict(extra="forbid")

    easy_hr: int | None = Field(ge=80, le=220, description="Heart rate up to which talking stays easy, null to clear")


class SettingsRead(Settings):
    """The settings as stored, with their version.

    Attributes:
        version: 0 until the settings are first saved; also sent as the ETag.
    """

    model_config = ConfigDict(extra="ignore")

    version: int = Field(ge=0, description="0 until the settings are first saved; also sent as the ETag")


class RaceFlag(BaseModel):
    """Whether a run was a race, as the athlete says.

    Attributes:
        is_race: True or False, or null to let the engine decide.
    """

    model_config = ConfigDict(extra="forbid")

    is_race: bool | None = Field(description="True, False, or null to let the engine decide")


class EffortFlag(BaseModel):
    """Whether a run is kept out of the reference efforts.

    Attributes:
        ignored: True to keep the run out of the efforts that set the level.
    """

    model_config = ConfigDict(extra="forbid")

    ignored: bool = Field(description="True to keep this run out of the reference efforts")


class RaceFlagResult(BaseModel):
    """The race flag of a run as saved.

    Attributes:
        activity_id: The run.
        is_race: The flag; null when the engine decides.
        version: Version of the run's flags; also sent as the ETag.
    """

    activity_id: uuid.UUID | int
    is_race: bool | None
    version: int = Field(ge=1, description="Version of the run's flags, shared with its effort flag; also the ETag")


class EffortFlagResult(BaseModel):
    """The effort flag of a run as saved.

    Attributes:
        activity_id: The run.
        ignored: Whether the run is kept out of the reference efforts.
        version: Version of the run's flags; also sent as the ETag.
    """

    activity_id: uuid.UUID | int
    ignored: bool
    version: int = Field(ge=1, description="Version of the run's flags, shared with its race flag; also the ETag")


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
LoadMethod = Literal["strap", "optical", "repaired", "pace", "typical", "assumed"]


class StatusRules(BaseModel):
    """Thresholds the status is judged against.

    Attributes:
        load_high: Share by which the last week's load exceeds the usual week before it counts as high.
        load_low: Share by which the last week's load falls short of the usual week before it counts as low.
        load_very_low: Ratio of the last week to the usual week under which the load is very low.
        very_low_days: Days the load must stay very low before detraining is shown.
        trend_up: Change of the long-term load over four weeks above which the load is rising.
        trend_down: Fall of the long-term load over four weeks above which the load is falling.
        idle_days: Days without activity before detraining is shown.
        break_days: Days without activity that count as a break.
        hold_days: Days a new status must last before it replaces the one shown.
        sleep_deficit_minutes: Minutes below the usual sleep that count as a deficit.
        fatigue_high: Fatigue rating from which fatigue counts as high.
    """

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


class HrvMarker(BaseModel):
    """Heart rate variability of the last week against its usual range.

    Attributes:
        recent: Mean logarithm of the last nights' HRV.
        low: Lower end of the usual range; null while the history is shorter.
        high: Upper end of the usual range; null while the history is shorter.
        below: Whether it is below the usual range.
        above: Whether it is above the usual range.
        nights: Nights measured.
    """

    recent: float
    low: float | None
    high: float | None
    below: bool
    above: bool
    nights: int


class RestingMarker(BaseModel):
    """Resting heart rate of the last week against the usual.

    Attributes:
        recent: Mean of the last nights.
        baseline: Usual resting heart rate.
        sd: Its spread.
        nights: Nights measured.
        acute: Whether a possible illness alert holds.
        elevated: Whether it is above the usual.
    """

    recent: float
    baseline: float
    sd: float
    nights: int
    acute: bool
    elevated: bool


class SleepMarker(BaseModel):
    """Sleep of the last week against the usual.

    Attributes:
        recent: Mean sleep of the last nights, in seconds.
        baseline: Usual sleep, in seconds.
        nights: Nights measured.
        short: Whether it is below the short-sleep limit.
        below_usual: Whether it is well below the usual.
        short_hours: The short-sleep limit, in hours.
    """

    recent: float
    baseline: float
    nights: int
    short: bool
    below_usual: bool
    short_hours: float


class FatigueMarker(BaseModel):
    """Fatigue the athlete reported lately.

    Attributes:
        recent: Mean rating of the last days.
        today: Today's rating; null when not rated.
        days: Days rated.
        high: Whether fatigue counts as high.
    """

    recent: float
    today: int | None
    days: int
    high: bool


class StatusBasis(BaseModel):
    """Figures of the day that gave the status shown.

    The other figures are served only with the status that decides on them.

    Attributes:
        day: That day.
        long_change: Change of the long-term load over four weeks.
        short_ratio: Last week's load over the usual week.
        break_days: Days without activity of the latest break, with `returning`.
        break_last_day: Last day of that break, with `returning`.
        idle_days: Days without activity up to that day, with `detraining` when they decided it.
        very_low: True with `detraining` when a very low load over two weeks decided it.
        resting_hr_nights: Resting heart rate of the night before that day and of that day, with
            `possible_illness`; null for a night not measured.
        resting_hr_limit: Resting heart rate above which a night counts as raised that day, with
            `possible_illness`.
        hrv: HRV marker of that day, with `strain_signals`.
        resting_hr: Resting heart rate marker of that day, with `strain_signals` and `possible_illness`.
        sleep: Sleep marker of that day, with `strain_signals`.
        fatigue: Fatigue marker of that day, with `strain_signals`.
    """

    day: datetime_date
    long_change: float
    short_ratio: float
    break_days: int | None = None
    break_last_day: datetime_date | None = None
    idle_days: int | None = None
    very_low: bool | None = None
    resting_hr_nights: list[float | None] | None = None
    resting_hr_limit: float | None = None
    hrv: HrvMarker | None = None
    resting_hr: RestingMarker | None = None
    sleep: SleepMarker | None = None
    fatigue: FatigueMarker | None = None


class ConfidenceMeasures(BaseModel):
    """The figures that gave the confidence of the status: load shares over the last 28 days, recent nights.

    Attributes:
        strap_share: Share of the load measured with a chest strap, from 0 to 1; null without any load over
            the 28 days.
        estimated_share: Share of the load estimated from pace, from the usual load or from the duration alone,
            from 0 to 1; null without any load over the 28 days.
        night_markers: Night markers tracked over the recent nights, out of three: HRV, resting heart rate and
            sleep.
    """

    strap_share: float | None
    estimated_share: float | None
    night_markers: int


class StatusLabel(BaseModel):
    """The status of the day and why.

    Attributes:
        code: The status.
        reasons: Codes of what led to it.
        confidence: How far the data can be trusted for it.
        confidence_measures: The figures that gave the confidence; null while there is too little data for a
            status, where the confidence is always low.
        caution: Whether a recovery marker calls for easy days whatever the status.
        tone: How the status should be shown.
        rules: Thresholds the status is judged against.
        long_change: Today's change of the long-term load over four weeks.
        short_ratio: Today's ratio of the last week's load to the usual week.
        level_change: Change of the level over six weeks; null while the history is shorter.
        basis: Figures of the day that gave the status.
    """

    code: StatusCode
    reasons: list[str]
    confidence: Literal["low", "medium", "high"]
    caution: bool
    tone: Literal["ok", "watch", "alert"]
    # The rest is absent while there is too little data for a status.
    confidence_measures: ConfidenceMeasures | None = None
    rules: StatusRules | None = None
    long_change: float | None = None
    short_ratio: float | None = None
    level_change: float | None = None
    basis: StatusBasis | None = None


class Athlete(BaseModel):
    """Heart rate figures of the athlete.

    Attributes:
        hr_max: Maximum heart rate used.
        hr_max_source: Where it comes from: the profile, the age or a default.
        hr_max_observed: Highest heart rate held with a chest strap over two years; null when none.
        hr_max_exceeded: Whether the observed maximum is above the one used.
        hr_rest: Resting heart rate used.
        hr_rest_measured: Whether the resting heart rate comes from recent nights rather than a default.
    """

    hr_max: float
    hr_max_source: Literal["profile", "age", "default"]
    hr_max_observed: float | None
    hr_max_exceeded: bool
    hr_rest: float
    hr_rest_measured: bool


class LoadDay(BaseModel):
    """Training load of one day.

    Attributes:
        day: The day.
        load: Load of the activities that day.
        estimated: Part of that load estimated without a heart rate.
        short: Short-term load, averaged over about a week.
        long: Long-term load, averaged over about six weeks.
        long_low: Lower end of the long-term load's range.
        long_high: Upper end of the long-term load's range.
    """

    day: datetime_date
    load: float
    estimated: float
    short: float
    long: float
    long_low: float
    long_high: float


class LongRunSpike(BaseModel):
    """A recent run longer than any of the month before.

    Attributes:
        activity_id: The run.
        day: Its day.
        distance: Its distance, in metres.
        previous_longest: Longest run of the month before it, in metres.
    """

    activity_id: uuid.UUID | int
    day: datetime_date
    distance: float
    previous_longest: float


class SpikeRule(BaseModel):
    """When a long run counts as a spike.

    Attributes:
        ratio: Share by which the run exceeds the previous longest.
        days: Days looked back for the previous longest.
    """

    ratio: float
    days: int


class Load(BaseModel):
    """Training load and how it changes.

    Attributes:
        days: Load of each day.
        week: Load of the last seven finished days.
        previous_weeks: Load of each of the four weeks before, most recent first.
        previous_mean: Weekly mean of the four weeks before; null while the history is shorter.
        monotony: Mean over spread of the last seven days' load; null when it does not vary.
        estimated_share_28d: Share of the last 28 days' load estimated without a heart rate.
        long_run_spikes: Recent runs longer than any of the month before.
        spike_rule: When a long run counts as a spike.
        weekly_km: Running kilometres per week over the last eight weeks.
        uncertainty: Relative uncertainty of the load for each way of measuring it.
    """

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
    """A data fault of an activity, long enough to matter.

    Attributes:
        channel: The recording it affects.
        name: The kind of fault.
        seconds: Seconds affected.
    """

    channel: Literal["hr", "speed"]
    name: str
    seconds: int


class ActivitySummary(BaseModel):
    """One activity as the training status reads it.

    Attributes:
        activity_id: The activity.
        day: Its local day.
        name: Its name.
        sport: Its sport.
        sub_sport: Its sub sport.
        minutes: Duration, in minutes.
        distance: Distance, in metres.
        ascent: Ascent, in metres.
        load: Training load.
        method: How the load was measured.
        uncertainty: Relative uncertainty of the load.
        hr_source: Where the heart rate comes from.
        hr_score: Share of the heart rate recording that is usable, 0 to 1.
        speed_score: Share of the speed recording that is usable, 0 to 1.
        flags: Data faults long enough to matter.
        hard: Whether it counts as a hard session.
        race: Whether it counts as a race.
        is_race: The athlete's race flag; null when the engine decides.
        ignored: Whether it is kept out of the reference efforts.
        low: Load below the easy heart rate.
        high: Load above the easy heart rate.
        fast_seconds: Seconds run faster than the 30-minute speed.
        fast_metres: Metres gained on the 30-minute speed while faster than it.
        version: Version of its race and effort flags, the If-Match of their writes.
    """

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
    # Added by the service after the engine, which knows no row: unset in what the engine returns.
    version: StrictInt = Field(
        default=1, ge=1, description="Version of its race and effort flags, the If-Match of their writes"
    )


class ReferenceEffort(ActivitySummary):
    """The training run whose effort currently sets the level.

    Attributes:
        effort_seconds: Duration of the effort, in seconds.
        effort_pace: Its flat-equivalent pace, seconds per kilometre.
    """

    effort_seconds: float
    effort_pace: float


class KeySession(BaseModel):
    """A recent training run whose effort is close to the level.

    Attributes:
        activity_id: The run.
        day: Its day.
        name: Its name.
        effort_seconds: Duration of the effort, in seconds.
        effort_pace: Its flat-equivalent pace, seconds per kilometre.
        worth_5k: 5 km time the effort is worth, in seconds.
        sets_level: Whether this effort currently sets the level.
    """

    activity_id: uuid.UUID | int
    day: datetime_date
    name: str
    effort_seconds: float
    effort_pace: float
    worth_5k: float
    sets_level: bool


class RacePrediction(BaseModel):
    """Predicted time over one race distance; every field null while the level is not known.

    Attributes:
        seconds: Predicted time, in seconds.
        low: Faster end of the range, in seconds.
        high: Slower end of the range, in seconds.
        pace: Predicted pace, seconds per kilometre.
    """

    seconds: float | None
    low: float | None
    high: float | None
    pace: float | None


RaceKey = Literal["5k", "10k", "half", "marathon"]


class PredictionPoint(BaseModel):
    """Predicted times of one past day, as known that day.

    Attributes:
        day: The day.
        low: Faster end of the range for each distance, in seconds.
        high: Slower end of the range for each distance, in seconds.
        ran: Times run in confirmed races that day, in seconds.
        five_km: Predicted 5 km time, in seconds.
        ten_km: Predicted 10 km time, in seconds.
        half: Predicted half marathon time, in seconds.
        marathon: Predicted marathon time, in seconds.
    """

    day: datetime_date
    low: dict[RaceKey, float]
    high: dict[RaceKey, float]
    ran: dict[RaceKey, float] = Field(default_factory=dict, description="Times run in confirmed races that day")
    five_km: float = Field(alias="5k")
    ten_km: float = Field(alias="10k")
    half: float
    marathon: float


class Accuracy(BaseModel):
    """How well the eve's prediction matched each confirmed race.

    Attributes:
        races: Races compared.
        mean_error: Mean absolute relative error; null without a race.
        too_slow: Races run faster than predicted.
    """

    races: int
    mean_error: float | None
    too_slow: int


class MarathonBasis(BaseModel):
    """What the training brings to the marathon prediction.

    Attributes:
        supported: Whether the training supports a marathon.
        readiness: How far the training supports a marathon, from 0 to 1.
        cost: Share of the time the lack of marathon training adds to the athlete's own curve.
        experience: Share of the time a first or a second marathon adds, apart from ``cost``.
        marathons_run: Marathons run up to the day read.
        parts: Times behind the prediction, in seconds: ``own`` is the athlete's own curve before the training cost;
            empty while the level is not known.
        weekly_km: Running kilometres per week over the last eight weeks.
        longest_run_km: Longest run of the last eight weeks, in kilometres.
    """

    supported: bool
    readiness: float = Field(description="How far the training supports a marathon, from 0 to 1")
    cost: float = Field(description="Share of the time the lack of marathon training adds to the athlete's own curve")
    experience: float = Field(description="Share of the time a first or a second marathon adds")
    marathons_run: int
    parts: dict[str, float]
    weekly_km: float
    longest_run_km: float


class HalfBasis(BaseModel):
    """What the training brings to the half marathon prediction.

    Attributes:
        cost: Share of the time the lack of half marathon training adds to the athlete's own curve.
        parts: Times behind the prediction, in seconds: ``own`` is the athlete's own curve before the training cost;
            empty while the level is not known.
    """

    cost: float = Field(
        description="Share of the time the lack of half marathon training adds to the athlete's own curve"
    )
    parts: dict[str, float]


class Predictions(BaseModel):
    """Race predictions and the efforts they rest on.

    Attributes:
        gamma: Endurance exponent of the athlete's curve.
        gamma_personal: Whether the exponent was fitted to the athlete rather than a default.
        level_sd: Uncertainty of the level.
        reference_age_days: Days since the effort that set the level; null without one.
        reference_fresh: Whether that effort is recent enough to trust the level.
        declared: Whether the level rests on a time or a VMA the athlete gave, no reference effort having come since.
        level_known: Whether anything measured or given places the level; without it, no time, pace or
            threshold is given, and the past days without it have no point in ``history``.
        accuracy: How well past predictions matched confirmed races.
        evidence_day: Day of the effort that set the level; null without one.
        reference: The training run that sets the level; null when a race does or there is none.
        key_sessions: Recent training runs close to the level.
        ignored: Runs kept out of the reference efforts.
        standard_tolerance: Relative gap to a standard distance under which a race counts as run over it.
        races: Prediction for each race distance.
        marathon: What the training brings to the marathon prediction.
        half: What the training brings to the half marathon prediction.
        history: Predictions of past days.
    """

    gamma: float
    gamma_personal: bool
    level_sd: float
    reference_age_days: int | None
    reference_fresh: bool
    declared: bool
    level_known: bool
    accuracy: Accuracy
    evidence_day: datetime_date | None
    reference: ReferenceEffort | None
    key_sessions: list[KeySession]
    ignored: list[ActivitySummary]
    standard_tolerance: float
    races: dict[RaceKey, RacePrediction]
    marathon: MarathonBasis
    half: HalfBasis
    history: list[PredictionPoint]


class SustainedPace(BaseModel):
    """Pace the athlete can hold for a duration; every field null while the level is not known.

    Attributes:
        pace: Pace, seconds per kilometre.
        pace_low: Faster end of its range.
        pace_high: Slower end of its range.
        hr: Heart rate expected at that pace.
    """

    pace: float | None
    pace_low: float | None
    pace_high: float | None
    hr: float | None


class SustainedPoint(BaseModel):
    """Sustained paces of one past day, as known that day, seconds per kilometre.

    Attributes:
        day: The day.
        half_hour: Pace held for 30 minutes.
        hour: Pace held for 60 minutes.
        hour_low: Faster end of the 60-minute pace's range.
        hour_high: Slower end of the 60-minute pace's range.
    """

    day: datetime_date
    half_hour: float = Field(alias="30")
    hour: float = Field(alias="60")
    hour_low: float = Field(alias="60_low")
    hour_high: float = Field(alias="60_high")


class LevelVerdict(BaseModel):
    """The level in words.

    Attributes:
        code: Uncertain without a recent reference effort, else rising or stable.
        weeks: Weeks the verdict looks back on or has held; null without a reference effort.
    """

    code: Literal["uncertain", "rising", "stable"]
    weeks: int | None


class IndexPoint(BaseModel):
    """Easy-running pace index of one day.

    Attributes:
        day: Day of the estimate.
        pace: Pace at the index heart rate, seconds per kilometre.
        pace_low: Faster end of its range.
        pace_high: Slower end of its range.
        runs: Days measured in the six weeks ending that day, 0 when none was.
    """

    day: datetime_date
    pace: float
    pace_low: float
    pace_high: float
    runs: int


class Fitness(BaseModel):
    """Sustained paces and the easy-running index.

    Attributes:
        thresholds: Pace held for 30 and for 60 minutes.
        threshold_history: Sustained paces of past days.
        fraction: Share of heart rate reserve the index is read at.
        index_hr: Heart rate the index is read at.
        verdict: The level in words.
        index: Easy-running pace index every seven days from its first day, then today.
        index_ended: Whether the index has days but none today, no run having been measured for more than 91 days.
    """

    thresholds: dict[Literal["30", "60"], SustainedPace]
    threshold_history: list[SustainedPoint]
    fraction: float
    index_hr: float
    verdict: LevelVerdict
    index: list[IndexPoint]
    index_ended: bool


class BalanceSessions(BaseModel):
    """Runs of the period by kind.

    Attributes:
        low: Mostly easy runs.
        high: Runs with much sustained work.
        anaerobic: Runs with enough work faster than the 30-minute speed.
    """

    low: int
    high: int
    anaerobic: int


class BalanceShare(BaseModel):
    """Load on one side of the easy heart rate.

    Attributes:
        value: The load.
        share: Its share of the total; null without load.
        share_low: Lower end of the share while the easy heart rate is a default; null otherwise.
        share_high: Upper end of the share while the easy heart rate is a default; null otherwise.
    """

    value: float
    share: float | None
    share_low: float | None
    share_high: float | None


class FastWork(BaseModel):
    """Time run faster than the 30-minute speed.

    Attributes:
        minutes: Minutes, weighted by how much faster; null without a level.
        usual_minutes: The same over a usual period before; null while the history is shorter.
        plain_minutes: Minutes, not weighted; null without a level.
        usual_weeks: Weeks the usual figure covers; null without it.
    """

    minutes: float | None
    usual_minutes: float | None
    plain_minutes: float | None
    usual_weeks: int | None


class BalanceParts(BaseModel):
    """The period's load split by intensity.

    Attributes:
        low: Load below the easy heart rate.
        high: Load above the easy heart rate.
        fast: Time run faster than the 30-minute speed.
    """

    low: BalanceShare
    high: BalanceShare
    fast: FastWork


class Balance(BaseModel):
    """Last weeks of endurance sports, described by intensity.

    Attributes:
        days: Days covered.
        total: Load of the endurance sports.
        other_share: Share of the load from other sports.
        sessions: Runs by kind.
        parts: Load split by intensity.
        easy_hr: Easy heart rate used.
        easy_hr_entered: Whether it is the athlete's own value.
        easy_hr_given: Value the athlete gave, used only when plausible; null when none.
        easy_hr_margin: Beats either way the shares' range is drawn with.
        fast_min_seconds: Shortest stretch counted as fast, in seconds.
        critical_pace: The 30-minute pace, seconds per kilometre; null without a level.
        fast_full_pace: Pace from which fast work counts in full; null without a level.
        verdict: Mostly easy, mixed or much sustained; null while the easy heart rate is a default.
    """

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
    """Heart rate and speed thresholds of the intensity zones.

    Attributes:
        lt1_hr: First threshold heart rate.
        lt1_entered: Whether it is the athlete's easy heart rate.
        lt2_hr: Second threshold heart rate.
        lt2_personal: Whether it was worked out from the athlete's runs.
        lt2_speed: Speed at the second threshold, in metres per second; null without a level.
        hr_rest: Resting heart rate.
        hr_rest_measured: Whether it comes from recent nights.
        hr_max: Maximum heart rate.
    """

    lt1_hr: float
    lt1_entered: bool
    lt2_hr: float
    lt2_personal: bool
    lt2_speed: float | None
    hr_rest: float
    hr_rest_measured: bool
    hr_max: float


class IntensitySessions(BaseModel):
    """Sessions of a window by intensity.

    Attributes:
        easy: Easy sessions.
        threshold: Threshold sessions.
        hard: Hard sessions.
    """

    easy: int
    threshold: int
    hard: int


class IntensityWindow(BaseModel):
    """Time in each intensity zone over a few weeks.

    Attributes:
        weeks: Weeks covered.
        seconds: Seconds in the easy, threshold and hard zones.
        share: Share of the time in each of them.
        sessions: Sessions by intensity.
    """

    weeks: int
    seconds: tuple[float, float, float]
    share: tuple[float, float, float]
    sessions: IntensitySessions


class IntensityUsual(BaseModel):
    """Time in each intensity zone of an ordinary four weeks, from the periods before the last four weeks.

    Attributes:
        seconds: Mean seconds per period in the easy, threshold and hard zones; a period without sport counts.
        weeks: Weeks the mean was read over.
    """

    seconds: tuple[float, float, float]
    weeks: int


class IntensitySessionDays(BaseModel):
    """Days of the last four weeks, today included, that the plan counts as a session.

    Attributes:
        count: Number of such days.
        last_day: The most recent of them; null without any.
    """

    count: int
    last_day: datetime_date | None


class Intensity(BaseModel):
    """Time in each intensity zone.

    Attributes:
        thresholds: Zone thresholds.
        four_weeks: The last four weeks.
        twelve_weeks: The last twelve weeks.
        usual: An ordinary four weeks; null on too short a history.
        session_days: The session days of the last four weeks.
    """

    thresholds: IntensityThresholds
    four_weeks: IntensityWindow
    twelve_weeks: IntensityWindow
    usual: IntensityUsual | None = None
    session_days: IntensitySessionDays | None = None


class SeriesPoint(BaseModel):
    """One night or day of a recovery series.

    Attributes:
        day: The day.
        value: The value.
        low: Lower end of that night's usual range, on the HRV series only.
        high: Upper end of that night's usual range, on the HRV series only.
    """

    day: datetime_date
    value: float
    # Usual range of that night, on the HRV series only.
    low: float | None = None
    high: float | None = None


class RecoverySeries(BaseModel):
    """Recovery values of the last months.

    Attributes:
        hrv: Heart rate variability.
        resting_hr: Resting heart rate.
        sleep: Sleep, in seconds.
        fatigue: Fatigue ratings.
    """

    hrv: list[SeriesPoint]
    resting_hr: list[SeriesPoint]
    sleep: list[SeriesPoint]
    fatigue: list[SeriesPoint]


class Recovery(BaseModel):
    """Recovery markers of this morning.

    Attributes:
        hrv: Heart rate variability; null without enough nights.
        resting_hr: Resting heart rate; null without enough nights.
        sleep: Sleep; null without enough nights.
        fatigue: Fatigue reported; null without a rating.
        unusual: Markers out of their usual range.
        tracked: Markers with enough data.
        series: Values of the last months.
    """

    hrv: HrvMarker | None
    resting_hr: RestingMarker | None
    sleep: SleepMarker | None
    fatigue: FatigueMarker | None
    unusual: list[Literal["hrv", "resting_hr", "sleep", "fatigue"]]
    tracked: int
    series: RecoverySeries


class Quality(BaseModel):
    """How the activities were recorded and the limits of the data checks.

    Attributes:
        hr_sources: Activities by heart rate source.
        load_methods: Activities by way of measuring the load.
        short_gap_seconds: Longest invalid stretch that is filled in, in seconds.
        max_invalid_share: Share of invalid data above which an effort is not used.
        steep_grade: Grade above which ground counts as steep.
    """

    hr_sources: dict[str, int]
    load_methods: dict[str, int]
    short_gap_seconds: int
    max_invalid_share: float
    steep_grade: float


SuggestionSignal = Literal["hrv_below", "resting_hr_elevated", "sleep_below_usual", "possible_illness", "unusual_night"]
GoalKind = Literal["5k", "10k", "half", "marathon", "road", "trail"]
GoalPhase = Literal["general", "lead", "specific", "taper", "race", "recovery", "after"]
GoalWeekPhase = Literal["general", "lead", "specific", "taper", "race"]


class SuggestionReason(BaseModel):
    """Why a day is what it is. Only the fields its code needs are present.

    Attributes:
        code: The reason.
        signals: Recovery signals behind it.
        day: Day it refers to.
        easy_days: Easy days that follow.
        days_off: Days without running before it.
        block: Training block it belongs to.
        recent_km: Recent long runs the long run starts from, in kilometres.
        cap_km: Longest the long run may be, in kilometres.
        share: Share of the past weeks that had a run on that weekday.
        kind: Kind of the race aimed at, on its day.
        phase: Phase of the race goal a session belongs to.
        goal_pace_s_km: Pace of the time the athlete aims at, in seconds per kilometre.
        kept_pace_s_km: Race pace the sessions keep instead, in seconds per kilometre.
        bound_share: Most the time aimed at may speed up the predicted race pace, as a share of it.
    """

    code: Literal[
        "paused",
        "restart",
        "after_recover",
        "after_big",
        "signals",
        "day_after_signals",
        "block_main",
        "block_upkeep",
        "profile_upkeep",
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
        "after_race",
        "race",
        "goal_main",
        "goal_upkeep",
        "goal_pace_capped",
        "taper_rest",
        "long_steady",
        "long_surges",
        "long_hills",
        "long_easy_light",
        "long_easy_return",
        "long_kept_easy",
    ]
    signals: list[SuggestionSignal] | None = None
    day: datetime_date | None = None
    easy_days: int | None = None
    days_off: int | None = None
    block: str | None = None
    recent_km: float | None = None
    cap_km: float | None = None
    share: float | None = None
    kind: GoalKind | None = None
    phase: GoalPhase | None = None
    goal_pace_s_km: float | None = None
    kept_pace_s_km: float | None = None
    bound_share: float | None = None


SessionType = Literal[
    "threshold",
    "vo2max",
    "hills",
    "pace_5k",
    "pace_10k",
    "pace_half",
    "pace_marathon",
    "pace_race",
    "uphill_long",
    "steady",
    "surges",
]


class SuggestedSession(BaseModel):
    """A quality session, or the blocks of a long run.

    Attributes:
        type: Kind of session.
        main: The session of the block, as opposed to the upkeep of the other quality.
        reps: Repetitions.
        rep_seconds: Duration of each repetition, in seconds.
        recovery_seconds: Recovery between repetitions; on a hill, the jog back down.
        pace_slow: Slower end of the target pace, seconds per kilometre; null when run by feel.
        pace_fast: Faster end of the target pace.
        warmup_seconds: Warm-up, in seconds.
        cooldown_seconds: Cool-down, in seconds.
        seconds: Warm-up, repetitions with their recoveries and cool-down.
    """

    type: SessionType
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
    """What to run on one day.

    Attributes:
        day: The day.
        is_done: A run was recorded on this day, which can only be today.
        kind: Kind of day.
        minutes: Duration, in minutes.
        load: Expected load.
        optional: Rest would do as well; not counted in the week.
        session: The quality session, or the blocks of a long run; null otherwise.
        distance_km: Distance of a long run or of the race; null on other days.
        km: Estimated at the athlete's easy pace; null during a pause.
        reasons: Why the day is what it is.
    """

    day: datetime_date
    is_done: bool = Field(description="A run was recorded on this day, which can only be today")
    kind: Literal["rest", "easy", "quality", "long", "pause", "race"]
    minutes: int
    load: int
    optional: bool = Field(description="Rest would do as well; not counted in the week")
    session: SuggestedSession | None = Field(
        description="The quality session, or the blocks of a long run; null otherwise"
    )
    distance_km: float | None
    km: float | None = Field(description="Estimated at the athlete's easy pace; null during a pause")
    reasons: list[SuggestionReason]


class SuggestionWeekReason(BaseModel):
    """Why the week aims at its load. Only the fields its code needs are present.

    The engine does not give `light_full_weeks`: it is read only in the weeks recorded with it.

    Attributes:
        code: The reason.
        signals: Recovery signals that lighten the week.
        usual: Usual weekly running load.
        raised: Share by which the usual load is raised.
        best_recent: Highest running load of the last two weeks.
        share: Mean share of the usual load over the taper days of the week.
        was: What the week would have aimed at without the taper.
    """

    code: Literal["light_signals", "light_block", "light_full_weeks", "usual", "gradual_return", "taper"]
    signals: list[SuggestionSignal] | None = None
    usual: float | None = None
    raised: float | None = None
    best_recent: float | None = None
    share: float | None = None
    was: Literal["light_signals", "usual"] | None = None


class SuggestionDoneDay(BaseModel):
    """What was recorded on a day of the week already behind.

    Attributes:
        day: The day.
        load: Running load recorded.
        minutes: Minutes of activity.
        km: Kilometres run.
        hard: Whether the day counts as a session.
        activity_id: The heaviest run of the day, the first one at equal load; null without a run.
    """

    day: datetime_date
    load: int
    minutes: int
    km: float
    hard: bool = Field(description="Whether the day counts as a session")
    # Optional: the suggestion rows kept before the field existed are read back with this model.
    activity_id: uuid.UUID | int | None = Field(default=None, description="The day's heaviest run; null without a run")


TrainingBlock = Literal["threshold", "vo2max", "hills"]
WeekMode = Literal["normal", "light", "restart"]


class SuggestionWeekFigures(BaseModel):
    """Figures of a week, as suggested. Only the start is present during a declared pause.

    Attributes:
        start: Monday of the week.
        target: Running load aimed at for the week.
        target_why: Why the week aims at that load.
        block: Training block of the week.
        block_week: Week of the block, from 1.
        projected: Running load the week comes to with the days suggested.
        projected_km: Kilometres the week comes to with the days suggested.
        long_km: Distance of the week's long run.
        mode: Normal, light, or restart after a break.
    """

    start: datetime_date
    target: float | None = None
    target_why: SuggestionWeekReason | None = None
    block: TrainingBlock | None = None
    block_week: int | None = None
    projected: float | None = None
    projected_km: float | None = None
    long_km: float | None = None
    mode: WeekMode | None = None


class SuggestionWeek(SuggestionWeekFigures):
    """Figures of this week, with what was recorded before today. A pause keeps the state of mind.

    Attributes:
        done_days: Each day of the week before today.
        done: Running load recorded before today.
        intent: State of mind the week was planned in, which sets how far a usual week is raised.
    """

    done_days: list[SuggestionDoneDay] = Field(description="Each day of the week before today")
    done: float | None = None
    intent: suggest.StateOfMind = "normal"


class SuggestionNextWeek(BaseModel):
    """The week after this one, as it would be suggested if every day until then were run as proposed.

    Attributes:
        week: Figures of the week.
        days: What to run on each day of the week.
    """

    week: SuggestionWeekFigures
    days: list[SuggestedDay]


class SuggestionOutlineDay(BaseModel):
    """The kind of a day of a later week, without any figure.

    Attributes:
        day: The day.
        kind: Kind of day.
        optional: Rest would do as well.
    """

    day: datetime_date
    kind: Literal["rest", "easy", "quality", "long", "pause", "race"]
    optional: bool = Field(description="Rest would do as well")


class SuggestionOutlineWeek(BaseModel):
    """A later week by its shape and its target load only.

    Replayed on real data, the weeks after the next kept their kinds of day but not their detailed figures; the
    target is what the plan aims at, not a forecast of what will be run.

    Attributes:
        start: Monday of the week.
        block: Training block of the week.
        block_week: Week of the block, from 1.
        target: Target load of the week, if every day until then is run as proposed.
        days: The kind of each day of the week.
    """

    start: datetime_date
    block: TrainingBlock | None
    block_week: int | None
    target: float | None = Field(description="Target load of the week, if every day until then is run as proposed")
    days: list[SuggestionOutlineDay]


class SuggestionAhead(BaseModel):
    """The weeks after this one, as they would be suggested if every day until then were run as proposed.

    Attributes:
        next: The week after this one, in full; null during a pause.
        outline: The three weeks after it, by their shape and target load only; empty during a pause.
    """

    next: SuggestionNextWeek | None = Field(default=None, description="The week after this one; null during a pause")
    outline: list[SuggestionOutlineWeek] = Field(
        default_factory=list,
        description="The three weeks after it, by their shape and target load only; empty during a pause",
    )


class SuggestionDone(BaseModel):
    """What was recorded today.

    Attributes:
        load: Running load recorded.
        minutes: Minutes run.
        km: Kilometres run.
        hard: Whether it counts as a session.
        activity_id: The heaviest run of the day, the first one at equal load; null without a run.
    """

    load: int
    minutes: int
    km: float
    hard: bool
    activity_id: uuid.UUID | int | None = Field(default=None, description="Today's heaviest run; null without a run")


class SuggestionPaces(BaseModel):
    """Seconds per kilometre.

    Attributes:
        threshold: Threshold pace; null while the level is not known.
        vo2max_slow: Slower end of the VO2max pace; null while the level is not known.
        vo2max_fast: Faster end of the VO2max pace; null while the level is not known.
        easy: Easy pace long and easy runs are counted at: the median of the easy runs of 20 minutes or more of the
            last eight weeks, else of all such runs, else the fast end of the endurance pace, else 306 s/km.
        endurance_slow: Slower end of the endurance pace written on easy and long runs; null while the level is not
            known, and in a suggestion kept before it existed.
        endurance_fast: Faster end of the endurance pace; equal to the slower one when it is the usual pace of the
            easy runs, no pulse being read.
    """

    threshold: float | None
    vo2max_slow: float | None
    vo2max_fast: float | None
    easy: float = Field(
        description="Easy pace long and easy runs are counted at: the median of the easy runs of 20 minutes or more"
        " of the last eight weeks, else of all such runs, else the fast end of the endurance pace, else 306 s/km"
    )
    endurance_slow: float | None = Field(
        default=None, description="Slower end of the endurance pace written on easy and long runs"
    )
    endurance_fast: float | None = Field(default=None, description="Faster end of the endurance pace")


class GoalPassage(BaseModel):
    """A mark of the race course and the time it is reached at the race pace.

    Attributes:
        km: Distance of the mark from the start, in kilometres.
        seconds: Elapsed time at the mark, in seconds.
    """

    km: float = Field(description="Distance of the mark from the start, in kilometres")
    seconds: int = Field(description="Elapsed time at the mark, in seconds")


class GoalWeekDone(BaseModel):
    """What was run in a week of the preparation, up to today and before the race day.

    Attributes:
        run_km: Kilometres run in the week.
        longest_run_km: Longest run of the week, in kilometres; 0 without a run.
        is_main_session_run: Whether a main specific session the plan proposed in the week was run for at least 80 % of
            its time; today's session counts from tomorrow.
    """

    run_km: float = Field(description="Kilometres run in the week")
    longest_run_km: float = Field(description="Longest run of the week, in kilometres; 0 without a run")
    is_main_session_run: bool = Field(
        description="Whether a main specific session the plan proposed in the week was run for at least 80 % of its "
        "time; today's session counts from tomorrow"
    )


class GoalWeek(BaseModel):
    """A week on the way to the race, as the plan reads it on its Monday.

    Attributes:
        start_date: Monday of the week.
        phase: Phase of the week: general training, the marathon's lengthening of the long run, the specific
            weeks, the taper or the race week.
        is_light: Whether the week is the light one of the cycle; never a week behind, nor any once the race day
            is past.
        done: What was run in the week, from the first week of the preparation to this one; null before and ahead,
            and in a suggestion kept before this field existed.
    """

    start_date: datetime_date = Field(description="Monday of the week")
    phase: GoalWeekPhase = Field(
        description="Phase of the week: general training, the marathon's lengthening of the long run, the specific "
        "weeks, the taper or the race week"
    )
    is_light: bool = Field(
        description="Whether the week is the light one of the cycle; never a week behind, nor any once the race day "
        "is past"
    )
    # Default: the suggestion rows kept before this field existed do not carry it.
    done: GoalWeekDone | None = Field(
        default=None,
        description="What was run in the week, from the first week of the preparation to this one; null before and "
        "ahead, and in a suggestion kept before this field existed",
    )


class GoalPreparation(BaseModel):
    """What the race preparation has been so far, from its first Monday to today and before the race day.

    Attributes:
        start_date: Monday the preparation starts on.
        longest_run_km: Longest run of the preparation, in kilometres; null while nothing was run.
        longest_run_date: Day of the first run that long; null while nothing was run.
        weekly_run_km: Kilometres run per week, averaged over the weeks of the preparation ended before this one and
            before the race week, leaving out those with three days or more in a declared pause; null without one.
        main_sessions_run: Weeks of the preparation in which a main specific session the plan proposed was run for at
            least 80 % of its time; today's session counts from tomorrow.
    """

    start_date: datetime_date = Field(description="Monday the preparation starts on")
    longest_run_km: float | None = Field(
        description="Longest run of the preparation, in kilometres; null while nothing was run"
    )
    longest_run_date: datetime_date | None = Field(
        description="Day of the first run that long; null while nothing was run"
    )
    weekly_run_km: float | None = Field(
        description="Kilometres run per week, averaged over the weeks of the preparation ended before this one and "
        "before the race week, leaving out those with three days or more in a "
        "declared pause; null without one"
    )
    main_sessions_run: int = Field(
        description="Weeks of the preparation in which a main specific session the plan proposed was run for at least "
        "80 % of its time; today's session counts from tomorrow"
    )


class SuggestionGoal(BaseModel):
    """The race aimed at and where the week stands on the way to it.

    Attributes:
        kind: Kind of race.
        distance_m: Distance of the race, in metres; null in a suggestion kept before this field existed.
        day: Day of the race.
        days_left: Days from today to the race; negative once it is past.
        phase: Phase of the week: general training, the marathon's lengthening of the long run, the specific
            weeks, the taper, the race week, the easy days after it, or the weeks the cycle is back.
        expected_seconds: Time predicted today for this distance, in seconds; null for a trail and once the race
            is past.
        low_seconds: Faster end of its range, in seconds; null for a trail and once the race is past.
        high_seconds: Slower end of its range, in seconds; null for a trail and once the race is past.
        target_seconds: Time the athlete aims at, in seconds; null when the plan follows the prediction, for a
            trail, and once the race is past.
        pace: Even pace of the race time shown, the planned time when one is entered, else today's prediction, in
            whole seconds per kilometre over the distance of the race; null for a trail and once the race is past.
        passages: Elapsed time at each mark of the course at that pace; empty for a trail and once the race is
            past.
        specific_weeks: Weeks of race-specific preparation the plan gives this race, before its taper.
        specific_weeks_left: Specific weeks still ahead of the taper, the current week counted; 0 from the
            taper on.
        taper_start_date: First day of the taper, any weekday; null in a suggestion kept before this field existed.
        weeks: Each week from the first of the preparation or this one, the earlier, to the race week, in order;
            kept as long as the plan keeps the race; empty in a suggestion kept before this field existed.
        preparation: What the preparation has been so far; null before its first day, and in a suggestion kept
            before this field existed.
    """

    kind: GoalKind
    day: datetime_date
    days_left: int = Field(description="Days from today to the race; negative once it is past")
    phase: GoalPhase
    expected_seconds: float | None = Field(
        description="Time predicted today for this distance, in seconds; null for a trail and once the race is past"
    )
    low_seconds: float | None = Field(
        description="Faster end of its range, in seconds; null for a trail and once the race is past"
    )
    high_seconds: float | None = Field(
        description="Slower end of its range, in seconds; null for a trail and once the race is past"
    )
    target_seconds: int | None = Field(
        description="Time the athlete aims at, in seconds; null when the plan follows the prediction, for a trail, "
        "and once the race is past"
    )
    # Defaults: the suggestion rows kept before these fields existed do not carry them.
    pace: int | None = Field(
        default=None,
        description="Even pace of the race time shown, the planned time when one is entered, else today's "
        "prediction, in whole seconds per kilometre over the distance of the race; null for a trail and once the "
        "race is past",
    )
    passages: list[GoalPassage] = Field(
        default_factory=list,
        description="Elapsed time at each mark of the course at that pace; empty for a trail and once the race is past",
    )
    specific_weeks: int = Field(
        description="Weeks of race-specific preparation the plan gives this race, before its taper"
    )
    specific_weeks_left: int = Field(
        description="Specific weeks still ahead of the taper, the current week counted; 0 from the taper on"
    )
    # Defaults: the suggestion rows kept before these fields existed do not carry them.
    distance_m: float | None = Field(
        default=None,
        description="Distance of the race, in metres; null in a suggestion kept before this field existed",
    )
    taper_start_date: datetime_date | None = Field(
        default=None,
        description="First day of the taper, any weekday; null in a suggestion kept before this field existed",
    )
    weeks: list[GoalWeek] = Field(
        default_factory=list,
        description="Each week from the first of the preparation or this one, the earlier, to the race week, in "
        "order; kept as long as the plan keeps the race; empty in a suggestion kept before this field existed",
    )
    preparation: GoalPreparation | None = Field(
        default=None,
        description="What the preparation has been so far; null before its first day, and in a suggestion kept "
        "before this field existed",
    )


SessionRole = Literal["main", "upkeep", "long", "strength_a", "strength_b"]


class SessionDays(BaseModel):
    """The weekday the athlete prefers for each kind of session, 0 for Monday to 6 for Sunday, null for none.

    Attributes:
        vo2max: Preferred weekday of the VMA sessions.
        threshold: Preferred weekday of the threshold sessions.
        hills: Preferred weekday of the hill sessions.
        runs_per_week: Running days planned in a usual week, 1 to 7; null to follow the athlete's habits.
    """

    model_config = ConfigDict(extra="forbid")

    vo2max: int | None = Field(ge=0, le=6, description="Preferred weekday of the VMA sessions")
    threshold: int | None = Field(ge=0, le=6, description="Preferred weekday of the threshold sessions")
    hills: int | None = Field(ge=0, le=6, description="Preferred weekday of the hill sessions")
    # Required with no default: an app that does not know the field gets a 422 instead of setting the week back to
    # automatic unnoticed when it saves a preferred day.
    runs_per_week: int | None = Field(
        ge=1,
        le=7,
        description="Running days planned in a usual week, 1 to 7; null to follow the athlete's habits",
    )


class SessionDaysRead(SessionDays):
    """The preferred session days as stored, with their version.

    Attributes:
        version: 0 until the days are first saved; also sent as the ETag.
    """

    model_config = ConfigDict(extra="ignore")

    version: int = Field(ge=0, description="0 until the days are first saved; also sent as the ETag")


EquipmentItem = Literal[
    "dumbbells", "heavy_dumbbells", "kettlebell", "barbell", "pull_up_bar", "bench", "gym_ball", "jump_rope"
]


class StrengthSettingsFields(BaseModel):
    """The strength settings as stored or sent, 0 for Monday to 6 for Sunday.

    Attributes:
        enabled: Whether strength sessions are suggested; off, the equipment and the days are kept.
        equipment: The equipment at hand, each once and sorted; empty for body weight alone.
        day_a: Weekday picked for session A, null for none.
        day_b: Weekday picked for session B, null for none.
    """

    model_config = ConfigDict(extra="forbid")

    # Required with no default: an app that does not know the field gets a 422 instead of switching strength
    # training back on unnoticed when it saves the equipment.
    enabled: bool = Field(
        description="Whether strength sessions are suggested; off, the equipment and the days are kept"
    )
    equipment: list[EquipmentItem] = Field(
        description="The equipment at hand, each once and sorted; empty for body weight alone"
    )
    day_a: int | None = Field(ge=0, le=6, description="Weekday picked for session A, null for none")
    day_b: int | None = Field(ge=0, le=6, description="Weekday picked for session B, null for none")

    @field_validator("equipment")
    @classmethod
    def _each_once_and_sorted(cls, equipment: list[EquipmentItem]) -> list[EquipmentItem]:
        return sorted(set(equipment))

    @model_validator(mode="after")
    def _two_sessions_on_two_days(self) -> Self:
        if self.day_a is not None and self.day_a == self.day_b:
            raise ValueError("Sessions A and B cannot be picked for the same weekday")
        return self


class StrengthSettings(StrengthSettingsFields):
    """What the athlete has for strength work and the weekday picked for each session, 0 for Monday to 6 for Sunday.

    Attributes:
        enabled: Whether strength sessions are suggested; off, the equipment and the days are kept.
        equipment: The equipment at hand, each once and sorted; empty for body weight alone.
        day_a: Weekday picked for session A, null for none.
        day_b: Weekday picked for session B, null for none.
    """

    # Not on `StrengthSettingsFields`: a pair saved before this rule must still be read, and the week keeps the
    # first session of the order on its day.
    @model_validator(mode="after")
    def _two_sessions_not_on_neighbouring_days(self) -> Self:
        if self.day_a is not None and self.day_b is not None and abs(self.day_a - self.day_b) in (1, 6):
            raise ValueError("Sessions A and B cannot be picked for two weekdays running")
        return self


class StrengthSettingsRead(StrengthSettingsFields):
    """The strength settings as stored, with their version.

    Attributes:
        version: 0 until the settings are first saved; also sent as the ETag.
    """

    model_config = ConfigDict(extra="ignore")

    version: int = Field(ge=0, description="0 until the settings are first saved; also sent as the ETag")


class GoalFields(BaseModel):
    """The race the athlete aims at, every field null when there is none.

    Attributes:
        day: Day of the race.
        kind: Kind of race: a standard road distance, road for a road race at another distance, or trail.
        distance_m: Distance of the race, in metres; 3 km to a marathon for a road race at another distance.
        ascent_m: Positive climb of a trail, in metres; null for a road race.
        target_seconds: Time the athlete aims at, in seconds; null to follow the prediction, and always for a trail.
    """

    day: datetime_date | None = Field(description="Day of the race")
    kind: GoalKind | None = Field(
        description="Kind of race: a standard road distance, road for a road race at another distance, or trail"
    )
    distance_m: float | None = Field(
        gt=0,
        le=1_000_000,
        description="Distance of the race, in metres; 3 km to a marathon for a road race at another distance",
    )
    ascent_m: float | None = Field(
        ge=0, le=100_000, description="Positive climb of a trail, in metres; null for a road race"
    )
    target_seconds: int | None = Field(
        gt=0,
        description="Time the athlete aims at, in seconds; null to follow the prediction, and always for a trail",
    )


class Goal(GoalFields):
    """The race to aim at, or every field null to remove the goal.

    A road race has no climb and runs its official distance, or 3 km to a marathon for `road`; a `road` race within
    3 % of a standard distance is saved as that race, at its official distance. A trail needs its climb, 0 when flat.
    The day is today or later. Only a road race takes a target time, and one run at 1.5 to 7 m/s over the distance
    given.
    """

    model_config = ConfigDict(extra="forbid")

    # Field validators rather than `_check_race`, so that a refusal names `distance_m` or `target_seconds`: the form
    # marks the fields a 422 names, and a model validator names none.
    @field_validator("distance_m")
    @classmethod
    def _check_distance(cls, distance_m: float | None, info: ValidationInfo) -> float | None:
        if distance_m is None or info.data.get("kind") != "road":
            return distance_m
        # Past a marathon neither the law of the prediction nor the cost of the preparation is established.
        if not predict.ROAD_MIN_M <= distance_m < predict.RACE_DISTANCES["marathon"] * (1 + predict.STANDARD_TOLERANCE):
            raise ValueError("A road race is 3 km to a marathon")
        return distance_m

    @field_validator("target_seconds")
    @classmethod
    def _check_target(cls, target_seconds: int | None, info: ValidationInfo) -> int | None:
        if target_seconds is None:
            return None
        kind = info.data.get("kind")
        if kind is None:
            raise ValueError("A target time needs its race")
        if kind == "trail":
            raise ValueError("A trail takes no target time")
        # A refused distance is missing from `info.data`: its refusal is enough. A road race is bounded on the
        # distance it is saved at, so that the race read back can be sent back.
        metres = info.data.get("distance_m") if kind == "road" else predict.RACE_DISTANCES[kind]
        if metres is None:
            return target_seconds
        metres = predict.official_distance(metres)
        low, high = predict.RACE_SPEED_RANGE
        if not low <= metres / target_seconds <= high:
            raise ValueError("The target time is not one a runner can run")
        return target_seconds

    @model_validator(mode="after")
    def _check_race(self) -> Self:
        if self.day is None and self.kind is None and self.distance_m is None and self.ascent_m is None:
            return self
        if self.day is None or self.kind is None or self.distance_m is None:
            raise ValueError("A goal needs its day, kind and distance, or every field null to remove it")
        if self.day < datetime_date.today():
            raise ValueError("The race day is in the past")
        if self.kind == "trail":
            if self.ascent_m is None:
                raise ValueError("A trail needs its climb, 0 when flat")
        elif self.ascent_m is not None:
            raise ValueError("Only a trail has a climb")
        elif self.kind == "road":
            # One name for a race: within 3 % of a standard distance it is that race, as a race run is read.
            # Set on `self`: what an after validator returns in its place is dropped when called through `__init__`.
            official = predict.official_distance(self.distance_m)
            for name in get_args(RaceKey):
                if predict.RACE_DISTANCES[name] == official:
                    self.kind, self.distance_m = name, official
        elif self.distance_m != predict.RACE_DISTANCES[self.kind]:
            raise ValueError(f"A {self.kind} is {predict.RACE_DISTANCES[self.kind]} metres")
        return self


class GoalRead(GoalFields):
    """The goal race as stored, with its version.

    The stored day may have passed since it was saved, so the read schema does not re-check the request's rules.

    Attributes:
        version: 0 until the goal is first saved; also sent as the ETag.
    """

    model_config = ConfigDict(extra="ignore")

    version: int = Field(ge=0, description="0 until the goal is first saved; also sent as the ETag")


class DeclaredLevelFields(BaseModel):
    """A race time and a VMA the athlete gave, each with its day; every field null when not given.

    Attributes:
        race_kind: Distance of the race.
        race_seconds: Time of the race, in seconds.
        race_day: Day the race was run.
        vma_kmh: VMA from a track or treadmill test, in km/h.
        vma_day: Day of that test.
    """

    race_kind: RaceKey | None = Field(description="Distance of the race")
    race_seconds: int | None = Field(gt=0, description="Time of the race, in seconds")
    race_day: datetime_date | None = Field(description="Day the race was run")
    vma_kmh: float | None = Field(description="VMA from a track or treadmill test, in km/h")
    vma_day: datetime_date | None = Field(description="Day of that test")


class DeclaredLevel(DeclaredLevelFields):
    """A race time and a VMA to start the level from, or every field null to clear them.

    The race is given whole (distance, time, day) or not at all, and so is the VMA (speed, day). The race speed is
    1.5 to 7 m/s, the VMA 8 to 26 km/h, and each day is today or up to two years before.
    """

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _check_level(self) -> Self:
        race = (self.race_kind, self.race_seconds, self.race_day)
        if any(v is not None for v in race) and any(v is None for v in race):
            raise ValueError("A race needs its distance, time and day, or all three null")
        if (self.vma_kmh is None) != (self.vma_day is None):
            raise ValueError("A VMA needs its speed and day, or both null")
        if self.race_kind is not None and self.race_seconds is not None:
            low, high = predict.RACE_SPEED_RANGE
            if not low <= predict.RACE_DISTANCES[self.race_kind] / self.race_seconds <= high:
                raise ValueError("The race time is not one a runner can run")
        if self.vma_kmh is not None and not 8.0 <= self.vma_kmh <= 26.0:
            raise ValueError("A VMA is between 8 and 26 km/h")
        today = datetime_date.today()
        for day in (self.race_day, self.vma_day):
            if day is not None and day > today:
                raise ValueError("The day is in the future")
            if day is not None and (today - day).days > predict.DECLARED_MAX_AGE_DAYS:
                raise ValueError("The day is more than two years ago")
        return self


class DeclaredLevelRead(DeclaredLevelFields):
    """The declared level as stored, with its version.

    The stored days may have grown older than two years since they were saved, so the read schema does not re-check
    the request's rules.

    Attributes:
        version: 0 until the level is first saved; also sent as the ETag.
    """

    model_config = ConfigDict(extra="ignore")

    version: int = Field(ge=0, description="0 until the level is first saved; also sent as the ETag")


class Intent(BaseModel):
    """The state of mind to train in.

    Attributes:
        intent: Maintain keeps the usual week, normal raises it a little, performance twice as much.
    """

    model_config = ConfigDict(extra="forbid")

    intent: suggest.StateOfMind = Field(
        description="Maintain keeps the usual week, normal raises it a little, performance twice as much"
    )


class IntentRead(Intent):
    """The state of mind as stored, with its version.

    Attributes:
        version: 0 until the state of mind is first saved; also sent as the ETag.
    """

    model_config = ConfigDict(extra="ignore")

    version: int = Field(ge=0, description="0 until the state of mind is first saved; also sent as the ETag")


class Focus(BaseModel):
    """A quality to work on for a number of weeks from this week, or both fields null to clear the choice.

    Attributes:
        quality: The quality to work on.
        weeks: How many weeks the choice lasts, this one included.
    """

    model_config = ConfigDict(extra="forbid")

    quality: TrainingBlock | None = Field(description="The quality to work on; null with weeks to clear the choice")
    weeks: int | None = Field(
        ge=1,
        le=suggest.FOCUS_MAX_WEEKS,
        description="How many weeks the choice lasts, this one included; null with quality to clear the choice",
    )

    @model_validator(mode="after")
    def _check_focus(self) -> Self:
        if (self.quality is None) != (self.weeks is None):
            raise ValueError("A quality needs its weeks, or both null")
        return self


class FocusRead(BaseModel):
    """The chosen quality as it stands today, with its version; every field but the version null once it has ended.

    Attributes:
        quality: The quality worked on.
        weeks: How many weeks the choice lasts, counted from the week it was saved.
        last_day: The Sunday that ends the last week of the choice.
        version: 0 until a choice is first saved; also sent as the ETag.
    """

    model_config = ConfigDict(extra="ignore")

    quality: TrainingBlock | None = Field(description="The quality worked on; null when no choice is running")
    weeks: int | None = Field(
        description="How many weeks the choice lasts, counted from the week it was saved; null when none is running"
    )
    last_day: datetime_date | None = Field(
        description="The Sunday that ends the last week of the choice; null when none is running"
    )
    version: int = Field(ge=0, description="0 until a choice is first saved; also sent as the ETag")


class MoveCreate(BaseModel):
    """A session of this week to do on another day.

    Attributes:
        role: The block's session, the upkeep session, the long run, or strength session A or B.
        day: A day from today to Sunday of this week.
    """

    model_config = ConfigDict(extra="forbid")

    role: SessionRole = Field(
        description="The block's session, the upkeep session, the long run, or strength session A or B"
    )
    day: datetime_date = Field(description="A day from today to Sunday of this week")


class Move(BaseModel):
    """A session moved to another day of this week.

    Attributes:
        id: The move.
        role: The session moved.
        day: Its new day.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: SessionRole
    day: datetime_date


StrengthExerciseCode = Literal[
    "leg_swings",
    "air_squat",
    "hip_raise",
    "lateral_band_walk",
    "jump_rope",
    "jump_squat",
    "lateral_leap_and_hop",
    "jump_lunge",
    "bulgarian_split_squat",
    "split_squat",
    "step_up",
    "reverse_lunge",
    "walking_lunge",
    "deadlift",
    "single_leg_deadlift",
    "kettlebell_swing",
    "single_leg_hip_raise",
    "single_leg_calf_raise",
    "runners_lunge_to_balance",
    "t_rotation_balance",
    "side_plank",
    "side_plank_feet_on_bench",
    "dead_bug",
    "hanging_knee_raise",
    "swiss_ball_rollout",
    "quadruped_leg_lift",
    "mountain_climber",
]
StrengthLoad = Literal["bodyweight", "bands", "dumbbells", "heavy_dumbbells", "kettlebell", "barbell"]


class StrengthExercise(BaseModel):
    """One exercise of a strength session, as a step of a watch workout reads it.

    Attributes:
        code: The exercise, one of the Garmin Connect catalogue.
        load: What carries the load.
        sets: Number of sets.
        reps: Repetitions of a set; null for an exercise held for a time.
        seconds: Duration of the work of a set, on one side.
        is_per_side: The set is done on each side, or each leg, in turn.
        reserve: Repetitions left before failure at the end of a set of the strength block; null when the set keeps
            none.
        hold_seconds: Seconds held at the top of each repetition; null when not held.
        rest_seconds: Rest after each set.
        during_rest: The exercise done in the first rests of this one; null for none.
    """

    code: StrengthExerciseCode = Field(description="The exercise, one of the Garmin Connect catalogue")
    load: StrengthLoad = Field(description="What carries the load")
    sets: int = Field(description="Number of sets")
    reps: int | None = Field(description="Repetitions of a set; null for an exercise held for a time")
    seconds: int | None = Field(description="Duration of the work of a set, on one side, in seconds")
    is_per_side: bool = Field(description="The set is done on each side, or each leg, in turn")
    reserve: int | None = Field(
        description="Repetitions left before failure at the end of a set of the strength block; "
        "null when the set keeps none"
    )
    hold_seconds: int | None = Field(description="Seconds held at the top of each repetition; null when not held")
    rest_seconds: int = Field(description="Rest after each set, in seconds")
    during_rest: "StrengthExercise | None" = Field(
        description="The exercise done in the first rests of this one, set up after each of its sets and followed "
        "by its own rest instead, never more sets than this one; null for none"
    )


class StrengthBlock(BaseModel):
    """A part of a strength session, in the order it is done.

    Attributes:
        kind: The part of the session.
        exercises: Its exercises, in order.
    """

    kind: Literal["warmup", "plyometric", "strength", "calf", "ankle", "core"]
    exercises: list[StrengthExercise]


class StrengthReason(BaseModel):
    """Why a strength session is given on its day or holds what it holds.

    Attributes:
        code: The reason.
        left: Sessions of the lead-in or of the return still to come, this one included; null for other reasons.
    """

    code: Literal[
        "moved", "preferred", "after_quality", "eve_of_quality", "lead_in", "return", "light_week", "no_heavy_load"
    ]
    left: int | None = Field(
        description="Sessions of the lead-in or of the return still to come, this one included; null for other reasons"
    )


class StrengthSession(BaseModel):
    """One of the two strength sessions of the week.

    Attributes:
        slot: Session a (knee dominant) or b (hip dominant).
        day: The day it was done, or the day it is given.
        is_done: It was recorded this week; its day is then the day it was done.
        minutes: Expected duration, in minutes.
        stage: The lead-in or the heavy stage.
        is_heavy: The main exercise has a heavy load.
        is_light: The week is a lighter one, with fewer sets and jumps.
        blocks: Its parts, in the order they are done.
        reasons: Why it is given on its day and holds what it holds.
        move_days: The days from today to Sunday it can be moved to, its own day included; empty once done.
    """

    slot: Literal["a", "b"] = Field(description="Session a (knee dominant) or b (hip dominant)")
    day: datetime_date
    is_done: bool = Field(description="It was recorded this week; its day is then the day it was done")
    minutes: int = Field(description="Expected duration, in minutes")
    stage: Literal["lead_in", "heavy"]
    is_heavy: bool = Field(description="The main exercise has a heavy load")
    is_light: bool = Field(description="The week is a lighter one, with fewer sets and jumps")
    blocks: list[StrengthBlock]
    reasons: list[StrengthReason]
    move_days: list[datetime_date] = Field(
        description="The days from today to Sunday it can be moved to, its own day included; empty once done"
    )


class StrengthWeek(BaseModel):
    """The strength sessions of this week, done or to come.

    Attributes:
        sessions: Zero to two sessions, in the order of the week; none during a pause.
    """

    sessions: list[StrengthSession] = Field(
        description="Zero to two sessions, in the order of the week; none during a pause"
    )


class Suggestion(BaseModel):
    """What to run today and until Sunday, from what was recorded before today.

    Attributes:
        day: Today.
        signals: Recovery signals of this morning.
        held: Yesterday's night signals, when this morning is clear.
        week: Figures of the week.
        days: What to run on each day from today to Sunday.
        strength: The strength sessions of the week, never among the days.
        ahead: The weeks after this one.
        done_today: What was recorded today; null when nothing.
        paces: Target paces.
        moves: Sessions moved this week, at most one per role.
        goal: The race aimed at; absent without one.
    """

    day: datetime_date
    signals: list[SuggestionSignal]
    held: list[SuggestionSignal] = Field(description="Yesterday's night signals, when this morning is clear")
    week: SuggestionWeek
    days: list[SuggestedDay]
    strength: StrengthWeek = Field(description="The strength sessions of the week, never among the days")
    ahead: SuggestionAhead = Field(default_factory=SuggestionAhead, description="The weeks after this one")
    done_today: SuggestionDone | None
    paces: SuggestionPaces
    moves: list[Move] = Field(default_factory=list, description="Sessions moved this week, at most one per role")
    goal: SuggestionGoal | None = Field(default=None, description="The race aimed at; absent without one")


def _monday(day: datetime_date) -> datetime_date:
    if day.weekday() != 0:
        raise ValueError("A week starts on a Monday")
    return day


WeekStart = Annotated[datetime_date, AfterValidator(_monday)]


class PastWeekFigures(BaseModel):
    """What a past week aimed at, as last suggested in it outside a pause. Only the figures suggested are present.

    Attributes:
        target: Running load aimed at for the week.
        target_why: Why the week aimed at that load.
        block: Training block of the week.
        block_week: Week of the block, from 1.
        mode: Normal, light, or restart after a break.
        long_km: Distance of the week's long run.
    """

    target: float | None = None
    target_why: SuggestionWeekReason | None = None
    block: TrainingBlock | None = None
    block_week: int | None = None
    mode: WeekMode | None = None
    long_km: float | None = None


class PastWeekDay(BaseModel):
    """One day of a past week.

    Attributes:
        date: The day.
        done: What was recorded on the day, at zero when nothing was.
        planned: The last suggestion kept for the day, from before its run when there was one; null when none was kept.
    """

    date: datetime_date
    done: SuggestionDoneDay = Field(description="What was recorded on the day, at zero when nothing was")
    planned: SuggestedDay | None = Field(
        description=(
            "The last suggestion kept for the day, from before its run when there was one; null when none was kept"
        )
    )


class PastWeekDistance(BaseModel):
    """A distance of a past week, as suggested on its Monday and as run.

    Attributes:
        planned: As suggested on the Monday, in kilometres.
        done: As run, in kilometres.
    """

    planned: float = Field(description="As suggested on the Monday, in kilometres")
    done: float = Field(description="As run, in kilometres")


class PastWeekSessions(BaseModel):
    """The quality sessions of a past week, as suggested on its Monday and as run.

    Attributes:
        planned: Sessions suggested on the Monday.
        done: Days run as a session, the long run left out.
    """

    planned: int = Field(description="Sessions suggested on the Monday")
    done: int = Field(description="Days run as a session, the long run left out")


class PastWeekReview(BaseModel):
    """A past week beside what was suggested on its Monday.

    Attributes:
        km: Kilometres of the week.
        sessions: Quality sessions of the week.
        longest_km: Longest run of the week, in kilometres; null when the Monday suggested no long run.
    """

    km: PastWeekDistance = Field(description="Kilometres of the week")
    sessions: PastWeekSessions = Field(description="Quality sessions of the week")
    longest_km: PastWeekDistance | None = Field(
        description="Longest run of the week, in kilometres; null when the Monday suggested no long run"
    )


class PastWeek(BaseModel):
    """A week before this one, Monday to Sunday.

    Attributes:
        start_date: Monday of the week.
        previous_start_date: Monday of the week before; null for the week of the first activity.
        days: The seven days of the week.
        week: What the week aimed at, as last suggested in it outside a pause; null without such a suggestion.
        review: The week beside what was suggested on its Monday; null when nothing was kept on the Monday, when
            the Monday was paused, or when the week was mostly paused.
    """

    start_date: datetime_date
    previous_start_date: datetime_date | None = Field(
        description="Monday of the week before; null for the week of the first activity"
    )
    days: list[PastWeekDay] = Field(description="The seven days of the week")
    week: PastWeekFigures | None = Field(
        description="What the week aimed at, as last suggested in it outside a pause; null without such a suggestion"
    )
    review: PastWeekReview | None = Field(
        description=(
            "The week beside what was suggested on its Monday; null when nothing was kept on the Monday, when the"
            " Monday was paused, or when the week was mostly paused"
        )
    )


class BlockSession(BaseModel):
    """A session of a block in one line, read on the laps the watch labelled.

    Attributes:
        activity_id: The run.
        date: Its local day.
        repetitions: Repetitions run, cut short ones included.
        shortest_seconds: Duration of the shortest repetition, in seconds.
        longest_seconds: Duration of the longest repetition, in seconds.
        work_seconds: Duration of all the repetitions, in seconds.
        work_metres: Distance of all the repetitions, in metres, on the lane for a lap that crosses a locked track;
            null for hills.
        max_bpm: Highest heart rate of the repetitions, in beats per minute; null when none was recorded.
        type: Kind of the quality session kept for its day; null unless the run followed it.
    """

    activity_id: uuid.UUID | int
    date: datetime_date = Field(description="Its local day")
    repetitions: int = Field(description="Repetitions run, cut short ones included")
    shortest_seconds: float = Field(description="Duration of the shortest repetition, in seconds")
    longest_seconds: float = Field(description="Duration of the longest repetition, in seconds")
    work_seconds: float = Field(description="Duration of all the repetitions, in seconds")
    work_metres: float | None = Field(
        description=(
            "Distance of all the repetitions, in metres, on the lane for a lap that crosses a locked track; null for"
            " hills"
        )
    )
    max_bpm: int | None = Field(
        description="Highest heart rate of the repetitions, in beats per minute; null when none was recorded"
    )
    type: SessionType | None = Field(
        description="Kind of the quality session kept for its day; null unless the run followed it"
    )


class Block(BaseModel):
    """Four weeks of the calendar, from the Monday that opens them.

    Attributes:
        start_date: First Monday of the block.
        end_date: Last Sunday of the block.
        block: What the block works on; null when a week of it readied a race or its weeks worked on more than one
            quality.
        weeks: Its finished weeks in order, each as a past week reads, none before the week of the first activity.
        sessions: The runs of the block until today that give repetitions, by day then by start.
    """

    start_date: datetime_date = Field(description="First Monday of the block")
    end_date: datetime_date = Field(description="Last Sunday of the block")
    block: TrainingBlock | None = Field(
        description=(
            "What the block works on; null when a week of it readied a race"
            " or its weeks worked on more than one quality"
        )
    )
    weeks: list[PastWeek] = Field(
        description=(
            "Its finished weeks in order, each as a past week reads, none before the week of the first activity"
        )
    )
    sessions: list[BlockSession] = Field(
        description="The runs of the block until today that give repetitions, by day then by start"
    )


class RepetitionSession(BlockSession):
    """A run that gives repetitions, read in one line on the laps the watch labelled.

    Attributes:
        kind: Always `repetitions`.
    """

    kind: Literal["repetitions"] = Field(description="Always `repetitions`")


class HardDaySession(BaseModel):
    """A day that counts as a session though none of its runs gives repetitions.

    Attributes:
        kind: Always `hard_day`.
        activity_id: The heaviest run of the day.
        date: The local day.
        duration_minutes: Duration of the day's running, in minutes.
        distance_km: Distance of the day's running, in kilometres.
    """

    kind: Literal["hard_day"] = Field(description="Always `hard_day`")
    activity_id: uuid.UUID | int = Field(description="The heaviest run of the day")
    date: datetime_date = Field(description="The local day")
    duration_minutes: int = Field(description="Duration of the day's running, in minutes")
    distance_km: float = Field(description="Distance of the day's running, in kilometres")


#: A session run, told apart by ``kind``.
RunSession = Annotated[RepetitionSession | HardDaySession, Field(discriminator="kind")]


class RunSessionPage(core_pagination.Page[RunSession]):
    """One page of the sessions run between two days, oldest first."""


class Pause(BaseModel):
    """A break from running declared by the athlete. It ends by hand or on the eve of the next run.

    Attributes:
        id: The pause.
        first_day: First day of the pause.
        last_day: Last day of the pause; null while it lasts.
    """

    id: uuid.UUID
    first_day: datetime_date
    last_day: datetime_date | None = Field(description="Null while the pause lasts")


class PlanningRace(BaseModel):
    """The race in its week, as suggested until it is run, then as run.

    Attributes:
        km: Kilometres of the race.
        load: Running load of the race.
    """

    km: float
    load: float


class PlanningWeek(BaseModel):
    """A week of the plan, from the block before this one to the race or to the end of the second block after this one.

    Attributes:
        start_date: Monday of the week.
        block: Training block of the week.
        block_week: Week of the block, from 1.
        phase: Phase of the week toward the race, read as on its Monday; for a week behind, that of the last
            suggestion kept in it, `race` when its race fell in the week; null without a race.
        done_km: Kilometres run in the week, today included; null for a week ahead.
        done_load: Running load recorded in the week, today included; null for a week ahead.
        planned_km: Kilometres the plan has the week come to: for a week behind, as suggested on its Monday; for
            this one, with today's run in place of today's suggestion. Null when there is none.
        planned_load: Running load the plan has the week come to, read as `planned_km` is; null when there is none.
        long_km: Distance of the week's long run; null for a week behind.
        race: The race, in its week only; null elsewhere.
        is_paused: Whether three days or more of the week are in a declared pause.
    """

    start_date: datetime_date = Field(description="Monday of the week")
    block: TrainingBlock
    block_week: int = Field(description="Week of the block, from 1")
    phase: GoalPhase | None = Field(
        description="Phase of the week toward the race, read as on its Monday; for a week behind, that of the last "
        "suggestion kept in it, race when its race fell in the week; null without a race"
    )
    done_km: float | None = Field(description="Kilometres run in the week, today included; null for a week ahead")
    done_load: float | None = Field(
        description="Running load recorded in the week, today included; null for a week ahead"
    )
    planned_km: float | None = Field(
        description="Kilometres the plan has the week come to: for a week behind, as suggested on its Monday; for "
        "this one, with today's run in place of today's suggestion. Null when there is none"
    )
    planned_load: float | None = Field(
        description="Running load the plan has the week come to, read as planned_km is; null when there is none"
    )
    long_km: float | None = Field(description="Distance of the week's long run; null for a week behind")
    race: PlanningRace | None = Field(description="The race, in its week only; null elsewhere")
    is_paused: bool = Field(description="Whether three days or more of the week are in a declared pause")


class Planning(BaseModel):
    """The plan as a whole, week by week, beside the suggestion.

    Attributes:
        weeks: Each week, in order and without a gap.
    """

    weeks: list[PlanningWeek] = Field(description="Each week, in order and without a gap")


class TrainingStatus(BaseModel):
    """Training status of the athlete.

    Attributes:
        generated_at: When it was computed.
        activities_total: Activities of the athlete.
        activities_pending: Activities not analysed yet.
        analysing: Whether the analysis is running.
        engine_version: Version of the analysis.
        status: The status of the day.
        athlete: Heart rate figures of the athlete.
        load: Training load.
        predictions: Race predictions.
        fitness: Sustained paces and the easy-running index.
        balance: Last weeks described by intensity.
        intensity: Time in each intensity zone.
        recovery: Recovery markers.
        quality: How the activities were recorded.
        races: Races, newest first.
        activities: Latest activities, newest first.
        suggestion: What to run until Sunday.
        planning: The plan as a whole, week by week; null without a suggestion.
        pause: The declared pause, while it lasts.
    """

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
    planning: Planning | None = None
    # Present while a declared pause lasts.
    pause: Pause | None = None


class FastBout(BaseModel):
    """A stretch run faster than the 30-minute speed.

    Attributes:
        start: Recorded seconds before it.
        seconds: Duration, in seconds.
        mean_speed: Mean speed, in metres per second.
        max_speed: Highest speed, in metres per second.
        metres: Distance, in metres.
        cadence: Mean cadence; null without a cadence recording.
        max_hr: Highest heart rate; null without a heart rate recording.
    """

    start: int
    seconds: int
    mean_speed: float
    max_speed: float
    metres: float
    cadence: float | None
    max_hr: float | None


class HeldRepetition(BaseModel):
    """One repetition as it was run.

    Attributes:
        seconds: Duration on the watch's timer, in seconds.
        metres: Distance, in metres; on the lane for a lap that crosses a locked track.
        max_bpm: Highest heart rate of its laps, in beats per minute; null when none was recorded.
    """

    seconds: float = Field(description="Duration on the watch's timer, in seconds")
    metres: float = Field(description="Distance, in metres; on the lane for a lap that crosses a locked track")
    max_bpm: int | None = Field(
        description="Highest heart rate of its laps, in beats per minute; null when none was recorded"
    )


class HeldRecovery(BaseModel):
    """What was run between two repetitions.

    Attributes:
        seconds: Duration on the watch's timer, in seconds.
        metres: Distance, in metres.
    """

    seconds: float = Field(description="Duration on the watch's timer, in seconds")
    metres: float = Field(description="Distance, in metres")


class HeldSession(BaseModel):
    """The quality session kept for the day of a run, beside what was held, read on the laps the watch labelled.

    Attributes:
        planned: The last suggestion kept for the day, from before the run.
        warmup_seconds: Everything run before the first repetition, in seconds.
        cooldown_seconds: Everything run after the last repetition, in seconds.
        repetitions: The repetitions, in the order run.
        recoveries: What was run between each repetition and the next.
    """

    planned: SuggestedDay = Field(description="The last suggestion kept for the day, from before the run")
    warmup_seconds: float = Field(description="Everything run before the first repetition, in seconds")
    cooldown_seconds: float = Field(description="Everything run after the last repetition, in seconds")
    repetitions: list[HeldRepetition] = Field(description="The repetitions, in the order run")
    recoveries: list[HeldRecovery] = Field(description="What was run between each repetition and the next")


class ActivityDetail(ActivitySummary):
    """One activity with its stretches run faster than the 30-minute speed.

    Attributes:
        critical_pace: The 30-minute pace, seconds per kilometre; null while the level is not known.
        fast_min_seconds: Shortest stretch counted, in seconds.
        bouts: The stretches.
        session: The quality session kept for its day beside what was held; null unless the run followed that
            session on a watch that labels its steps.
    """

    critical_pace: float | None
    fast_min_seconds: int
    bouts: list[FastBout]
    session: HeldSession | None = Field(
        default=None,
        description=(
            "The quality session kept for its day beside what was held; null unless the run followed that session"
            " on a watch that labels its steps"
        ),
    )


class LapLabel(BaseModel):
    """One lap of a run.

    Attributes:
        lap_id: The lap.
        flat_pace: Its flat-equivalent pace, seconds per kilometre; null when unknown.
        fast: Whether it was run fast for the level of that day.
    """

    lap_id: uuid.UUID | int
    flat_pace: float | None
    fast: bool


class LapLabels(BaseModel):
    """Laps of a run without a programmed workout.

    Attributes:
        fast_pace: Pace from which a lap counts as fast; null when the laps are not labelled (not a run, no level
            that day, no laps, or laps of a programmed workout).
        laps: The laps.
    """

    fast_pace: float | None
    laps: list[LapLabel]
