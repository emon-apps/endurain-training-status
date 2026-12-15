/** Shapes returned by `/training_status`, kept as the backend sends them. */

import type { Schemas } from '@/types'

export type StatusCode =
  | 'insufficient_data'
  | 'possible_illness'
  | 'detraining'
  | 'paused'
  | 'returning'
  | 'strain_signals'
  | 'recovery'
  | 'productive'
  | 'building'
  | 'easing'
  | 'maintaining'

export type Confidence = 'low' | 'medium' | 'high'
export type LoadMethod = 'strap' | 'optical' | 'repaired' | 'pace' | 'typical' | 'assumed'
export type RaceKey = '5k' | '10k' | 'half' | 'marathon'

export interface StatusRules {
  load_high: number
  load_low: number
  load_very_low: number
  very_low_days: number
  trend_up: number
  trend_down: number
  idle_days: number
  break_days: number
  hold_days: number
  sleep_deficit_minutes: number
  fatigue_high: number
}

export interface StatusLabel {
  code: StatusCode
  reasons: string[]
  confidence: Confidence
  /** Null while there is too little data for a status, absent from copies kept before it was served. */
  confidence_measures?: Schemas['ConfidenceMeasures'] | null
  /** A recovery marker is off: the advice becomes to keep the next days easy. */
  caution: boolean
  tone: 'ok' | 'watch' | 'alert'
  rules?: StatusRules
  long_change?: number
  short_ratio?: number
  level_change?: number | null
  /** Figures of the day that gave the status. It differs from today while a new status is being confirmed. */
  basis?: StatusBasis
}

/** The figures after `short_ratio` come only with the status that decides on them. */
export interface StatusBasis {
  day: string
  long_change: number
  short_ratio: number
  break_days?: number | null
  break_last_day?: string | null
  idle_days?: number | null
  very_low?: boolean | null
  /** The night before the day, then the day; null for a night not measured. */
  resting_hr_nights?: (number | null)[] | null
  resting_hr_limit?: number | null
  hrv?: Marker | null
  resting_hr?: Marker | null
  sleep?: Marker | null
  fatigue?: FatigueMarker | null
}

export interface LoadDay {
  day: string
  load: number
  estimated: number
  short: number
  long: number
  long_low: number
  long_high: number
}

export interface LongRunSpike {
  activity_id: string
  day: string
  distance: number
  previous_longest: number
}

export interface RacePrediction {
  seconds: number | null
  low: number | null
  high: number | null
  pace: number | null
}

export interface PredictionPoint {
  day: string
  low: Record<RaceKey, number>
  high: Record<RaceKey, number>
  /** Times run in confirmed races that day. */
  ran: Partial<Record<RaceKey, number>>
  '5k': number
  '10k': number
  half: number
  marathon: number
}

export interface IndexPoint {
  day: string
  pace: number
  pace_low: number
  pace_high: number
  runs: number
}

export interface SustainedPace {
  pace: number | null
  pace_low: number | null
  pace_high: number | null
  hr: number | null
}

export type BalanceKey = 'low' | 'high' | 'fast'

export type BalanceVerdict = 'mostly_easy' | 'mixed' | 'much_sustained'

export interface BalanceShare {
  value: number
  share: number | null
  /** Range of the share while the easy threshold is a default; null once the athlete has given it. */
  share_low: number | null
  share_high: number | null
}

export interface Balance {
  days: number
  /** Load of the endurance sports, the only ones split here. */
  total: number
  other_share: number
  /** Runs only. */
  sessions: { low: number; high: number; anaerobic: number }
  parts: {
    low: BalanceShare
    high: BalanceShare
    /** Minutes weighted by pace; plain_minutes is the time itself. */
    fast: {
      minutes: number | null
      usual_minutes: number | null
      plain_minutes: number | null
      usual_weeks: number | null
    }
  }
  easy_hr: number
  easy_hr_entered: boolean
  easy_hr_given: number | null
  easy_hr_margin: number
  fast_min_seconds: number
  critical_pace: number | null
  /** Pace from which a minute of fast running counts in full. */
  fast_full_pace: number | null
  /** A statement on the split, only once the easy threshold is the athlete's own. */
  verdict: BalanceVerdict | null
}

export interface IntensityWindow {
  weeks: number
  seconds: [number, number, number]
  share: [number, number, number]
  sessions: { easy: number; threshold: number; hard: number }
}

export interface Marker {
  recent: number
  nights: number
  baseline?: number
  sd?: number
  /** Usual HRV range, null while there are too few nights to set one. */
  low?: number | null
  high?: number | null
  below?: boolean
  above?: boolean
  acute?: boolean
  elevated?: boolean
  short?: boolean
  short_hours?: number
  below_usual?: boolean
}

export interface FatigueMarker {
  recent: number
  today: number | null
  days: number
  high: boolean
}

export type RecoveryMarker = 'hrv' | 'resting_hr' | 'sleep' | 'fatigue'

export interface DataFlag {
  channel: 'hr' | 'speed'
  name: string
  seconds: number
}

export interface SeriesPoint {
  day: string
  value: number
  /** Usual range on that day, for HRV. */
  low?: number | null
  high?: number | null
}

export interface ActivitySummary {
  activity_id: string
  /** Version of its race and effort flags. Absent from what the engine alone returns; the server adds it. */
  version?: number
  day: string
  name: string
  sport: string
  sub_sport: string
  minutes: number
  distance: number
  ascent: number
  load: number
  method: LoadMethod
  uncertainty: number
  hr_source: 'strap' | 'optical' | 'none'
  hr_score: number
  speed_score: number
  /** Data faults long enough to matter; shorter ones are left out by the engine. */
  flags: DataFlag[]
  hard: boolean
  race: boolean
  is_race: boolean | null
  ignored: boolean
  low: number
  high: number
  fast_seconds: number
  fast_metres: number
}

/** The training session that currently sets the level, with the stretch that counted. */
export interface ReferenceEffort extends ActivitySummary {
  effort_seconds: number
  effort_pace: number
}

export type SuggestionSignal =
  'hrv_below' | 'resting_hr_elevated' | 'sleep_below_usual' | 'possible_illness' | 'unusual_night'

export type SuggestionKind = SuggestedDay['kind']
export type SessionType = SuggestedSession['type']
/** The block a week's cycle runs through; a race's sessions are named apart. */
export type BlockType = 'threshold' | 'vo2max' | 'hills'
/** Kind of race aimed at. */
export type GoalKind = Schemas['SuggestionGoal']['kind']
/** Where the week stands on the way to the race. */
export type GoalPhase = Schemas['SuggestionGoal']['phase']
/** A week of the race, from the first of its preparation or this one to the race week. */
export type GoalWeek = Schemas['GoalWeek']
export type GoalWeekDone = Schemas['GoalWeekDone']
export type GoalWeekPhase = GoalWeek['phase']

/** Why a day is what it is; only the fields its code needs are sent. */
export interface SuggestionReason {
  code:
    | 'paused'
    | 'restart'
    | 'after_recover'
    | 'after_big'
    | 'signals'
    | 'day_after_signals'
    | 'block_main'
    | 'block_upkeep'
    | 'profile_upkeep'
    | 'after_session'
    | 'long_basis'
    | 'long_shortened'
    | 'long_halved'
    | 'long_done'
    | 'or_long_run'
    | 'rare_day'
    | 'possible_illness'
    | 'moved'
    | 'preferred_day'
    | 'move_blocked'
    | 'back_to_back'
    | 'preferred_unavailable'
    | 'after_long'
    | 'rating_more_work'
    | 'rating_less_work'
    | 'rating_longer'
    | 'rating_shorter'
    | 'after_race'
    | 'race'
    | 'goal_main'
    | 'goal_upkeep'
    | 'goal_pace_capped'
    | 'taper_rest'
    | 'long_steady'
    | 'long_surges'
    | 'long_hills'
    | 'long_easy_light'
    | 'long_easy_return'
    | 'long_kept_easy'
  signals?: SuggestionSignal[] | null
  day?: string | null
  easy_days?: number | null
  days_off?: number | null
  /** A string in the generated schema, which the days of a past or coming week are read through. */
  block?: string | null
  recent_km?: number | null
  cap_km?: number | null
  share?: number | null
  kind?: GoalKind | null
  phase?: GoalPhase | null
  goal_pace_s_km?: number | null
  kept_pace_s_km?: number | null
  bound_share?: number | null
}

/** A quality session, or the blocks of a long run. */
export interface SuggestedSession {
  type:
    | 'threshold'
    | 'vo2max'
    | 'hills'
    | 'pace_5k'
    | 'pace_10k'
    | 'pace_half'
    | 'pace_marathon'
    | 'pace_race'
    | 'uphill_long'
    | 'steady'
    | 'surges'
  main: boolean
  reps: number
  rep_seconds: number
  /** On a hill, the jog back down. */
  recovery_seconds: number | null
  pace_slow: number | null
  pace_fast: number | null
  warmup_seconds: number
  cooldown_seconds: number
  /** Warm-up, repetitions with their recoveries and cool-down. */
  seconds: number
}

export interface SuggestedDay {
  day: string
  /** A run was recorded on this day, which can only be today. */
  is_done: boolean
  kind: 'rest' | 'easy' | 'quality' | 'long' | 'pause' | 'race'
  /** On a race day, the time the plan counts for the race, not a prediction to show. */
  minutes: number
  load: number
  optional: boolean
  session: SuggestedSession | null
  /** Distance of a long run or of the race. */
  distance_km: number | null
  /** Estimated at the athlete's easy pace; null during a pause. */
  km: number | null
  reasons: SuggestionReason[]
}

export interface SuggestionDoneDay {
  day: string
  load: number
  minutes: number
  km: number
  /** Whether the day counts as a session. */
  hard: boolean
  /** The heaviest run of the day; absent from an answer kept from before the server named it. */
  activity_id?: Schemas['SuggestionDoneDay']['activity_id']
}

export interface SuggestionWeek {
  start: string
  /** Each day of the week before today. */
  done_days: SuggestionDoneDay[]
  target?: number | null
  target_why?: {
    code:
      'light_signals' | 'light_block' | 'light_full_weeks' | 'usual' | 'gradual_return' | 'taper'
    signals?: SuggestionSignal[] | null
    usual?: number | null
    raised?: number | null
    best_recent?: number | null
    /** Mean share of the usual load over the taper days of the week. */
    share?: number | null
    was?: 'light_signals' | 'usual' | null
  } | null
  block?: BlockType | null
  block_week?: number | null
  done?: number | null
  projected?: number | null
  projected_km?: number | null
  long_km?: number | null
  mode?: 'normal' | 'light' | 'restart' | null
  /** Absent from a body served before the state of mind existed, which reads as normal. */
  intent?: Intent['intent'] | null
}

/** What to run today and until Sunday, drawn from what was recorded before today. */
export interface Suggestion {
  day: string
  signals: SuggestionSignal[]
  held: SuggestionSignal[]
  week: SuggestionWeek
  days: SuggestedDay[]
  done_today: Omit<SuggestionDoneDay, 'day'> | null
  /**
   * Seconds per kilometre; easy is the median of the easy runs of the last eight weeks. The paces
   * of the sessions are null while the level is not known.
   */
  paces: {
    threshold: number | null
    vo2max_slow: number | null
    vo2max_fast: number | null
    easy: number
    /** Endurance pace of easy and long runs, slow end first; absent from a status served before it. */
    endurance_slow?: number | null
    endurance_fast?: number | null
  }
  /** Sessions moved this week, at most one per role. */
  moves: Move[]
  /** The race aimed at; absent without one, and once it changes nothing any more. */
  goal?: SuggestionGoal | null
  strength: StrengthWeek
  /** The weeks after this one; absent from a body served before they existed, which reads as a pause. */
  ahead?: Schemas['SuggestionAhead']
}

export interface Athlete {
  hr_max: number
  hr_max_source: 'profile' | 'age' | 'default'
  hr_max_observed: number | null
  hr_max_exceeded: boolean
  hr_rest: number
  hr_rest_measured: boolean
}

export interface TrainingStatus {
  generated_at: string
  activities_total: number
  activities_pending: number
  analysing: boolean
  engine_version: number
  status: StatusLabel
  athlete?: Athlete
  load?: {
    days: LoadDay[]
    week: number
    previous_weeks: number[]
    previous_mean: number | null
    monotony: number | null
    estimated_share_28d: number
    long_run_spikes: LongRunSpike[]
    spike_rule: { ratio: number; days: number }
    weekly_km: number
    uncertainty: Record<LoadMethod, number>
  }
  predictions?: {
    gamma: number
    gamma_personal: boolean
    level_sd: number
    /** Days since the last effort that set the level, and whether that still counts as recent. */
    reference_age_days: number | null
    reference_fresh: boolean
    /** Whether the level rests on a race time or a VMA the athlete gave, no reference effort having come since. */
    declared: boolean
    /** False while nothing places the level; absent from an answer cached before the field. */
    level_known?: boolean
    accuracy: { races: number; mean_error: number | null; too_slow: number }
    evidence_day: string | null
    reference: ReferenceEffort | null
    /** Recent training efforts close to the level, with the 5 km time each one shows is within reach. */
    key_sessions: {
      activity_id: string
      day: string
      name: string
      effort_seconds: number
      effort_pace: number
      worth_5k: number
      sets_level: boolean
    }[]
    ignored: ActivitySummary[]
    standard_tolerance: number
    races: Record<RaceKey, RacePrediction>
    marathon: {
      supported: boolean
      /** How far the training supports a marathon, from 0 to 1. */
      readiness: number
      /** Share of the time the lack of marathon training adds to the athlete's own curve. */
      cost: number
      /** Share of the time a first or a second marathon adds; absent from an answer cached before the field. */
      experience?: number
      marathons_run?: number
      parts: Record<string, number>
      weekly_km: number
      longest_run_km: number
    }
    /** Absent from an answer cached before the field. */
    half?: {
      /** Share of the time the lack of half marathon training adds to the athlete's own curve. */
      cost: number
      parts: Record<string, number>
    }
    history: PredictionPoint[]
  }
  fitness?: {
    thresholds: Record<'30' | '60', SustainedPace>
    threshold_history: {
      day: string
      '30': number
      '60': number
      '60_low': number
      '60_high': number
    }[]
    fraction: number
    index_hr: number
    verdict: { code: 'uncertain' | 'rising' | 'stable'; weeks: number | null }
    index: IndexPoint[]
    // Optional: a response cached by the app before the field existed lacks it.
    index_ended?: boolean
  }
  balance?: Balance
  intensity?: {
    thresholds: {
      lt1_hr: number
      lt1_entered: boolean
      lt2_hr: number
      lt2_personal: boolean
      lt2_speed: number | null
      hr_rest: number
      hr_rest_measured: boolean
      hr_max: number
    }
    four_weeks: IntensityWindow
    twelve_weeks: IntensityWindow
    usual?: { seconds: [number, number, number]; weeks: number } | null
    session_days?: { count: number; last_day: string | null } | null
  }
  recovery?: {
    hrv: Marker | null
    resting_hr: Marker | null
    sleep: Marker | null
    fatigue: FatigueMarker | null
    unusual: RecoveryMarker[]
    tracked: number
    series: {
      hrv: SeriesPoint[]
      resting_hr: SeriesPoint[]
      sleep: SeriesPoint[]
      fatigue: SeriesPoint[]
    }
  }
  quality?: {
    hr_sources: Record<string, number>
    load_methods: Record<string, number>
    short_gap_seconds: number
    max_invalid_share: number
    steep_grade: number
  }
  races?: ActivitySummary[]
  activities?: ActivitySummary[]
  suggestion?: Suggestion | null
  /** The plan week by week; absent from a status served before it, null without a suggestion. */
  planning?: Planning | null
  pause?: Pause | null
}

/** A break from running declared by the athlete; ends by hand or on the eve of the next run. */
export interface Pause {
  id: string
  first_day: string
  last_day: string | null
}

export interface FastBout {
  start: number
  seconds: number
  mean_speed: number
  max_speed: number
  metres: number
  cadence: number | null
  max_hr: number | null
}

/** A quality session kept for the day of a run, beside what was held on the laps the watch labelled. */
export interface HeldSession {
  planned: SuggestedDay
  warmup_seconds: number
  cooldown_seconds: number
  repetitions: { seconds: number; metres: number; max_bpm: number | null }[]
  recoveries: { seconds: number; metres: number }[]
}

export interface ActivityDetail extends ActivitySummary {
  critical_pace: number | null
  fast_min_seconds: number
  bouts: FastBout[]
  /** Absent from an answer kept by the app before it was sent. */
  session?: HeldSession | null
}

export interface LapLabels {
  /** Pace on the flat (s/km) from which a lap counts as fast, null when the level is unknown. */
  fast_pace: number | null
  laps: { lap_id: string; flat_pace: number | null; fast: boolean }[]
}

/** The block's session, the upkeep session or the long run. */
export type SessionRole = Schemas['Move']['role']
/** A session moved to another day of this week. */
export type Move = Schemas['Move']
/** The weekday preferred for each kind of session, 0 for Monday, with its version. */
export type SessionDays = Schemas['SessionDaysRead']
/** What the athlete told the module about themselves, with its version. */
export type Settings = Schemas['SettingsRead']
/** A run's race flag as saved, with the version of its flags. */
export type RaceFlagResult = Schemas['RaceFlagResult']
/** A run's effort flag as saved, with the version of its flags. */
export type EffortFlagResult = Schemas['EffortFlagResult']
/** How tired the athlete felt on a day, with its version: no rating at version 0 while never rated. */
export type FatigueRating = Schemas['FatigueRatingRead']
/** The race aimed at and where the week stands on the way to it; no time for a trail nor once it is past. */
export type SuggestionGoal = Schemas['SuggestionGoal']
export type PastWeek = Schemas['PastWeek']
export type PastWeekReview = Schemas['PastWeekReview']
/** The plan as a whole, each week from the block before this one to the race or two blocks on. */
export type Planning = Schemas['Planning']
export type PlanningWeek = Schemas['PlanningWeek']
/** Four weeks from the Monday that opens them: the finished weeks, and each session run in them in one line. */
export type Block = Omit<Schemas['Block'], 'sessions'> & { sessions: BlockSession[] }
export type BlockSession = Omit<Schemas['BlockSession'], 'type'> & {
  /** Kind of the session kept for its day, null unless the run followed it; absent from an answer cached before. */
  type?: SessionType | null
}
/** The sessions run between two days, oldest first: a run read in one line, or a hard day. */
export type RunSessionPage = Schemas['RunSessionPage']
export type RunSession = RunSessionPage['items'][number]
/** The kind of a day of a later week, which carries no figure. */
export type OutlineDay = Schemas['SuggestionOutlineDay']
/** The race the athlete aims at as stored, with its version: every field null at version 0 without one. */
export type RaceGoal = Schemas['GoalRead']
/** The race to aim at as sent, every field null to remove it. */
export type RaceGoalFields = Schemas['Goal']
/** The race time and the VMA the athlete gave as stored, with its version: every field null at version 0. */
export type DeclaredLevel = Schemas['DeclaredLevelRead']
/** The race time and the VMA as sent, every field null to clear them. */
export type DeclaredLevelFields = Schemas['DeclaredLevel']
/** The strength sessions of this week, done or to come; kept out of `days`, even on a day with a run. */
export type StrengthWeek = Schemas['StrengthWeek']
export type StrengthSession = Schemas['StrengthSession']
export type StrengthBlock = Schemas['StrengthBlock']
export type StrengthExercise = Schemas['StrengthExercise']
export type StrengthReason = Schemas['StrengthReason']
/** The equipment at hand and the weekday picked for each session, 0 for Monday, with its version. */
export type StrengthSettings = Schemas['StrengthSettingsRead']
/** The state of mind, which sets how far a usual week is raised, with its version. */
export type Intent = Schemas['IntentRead']
/** The quality worked on for a number of weeks, with the Sunday it ends on and its version. */
export type Focus = Schemas['FocusRead']
/** A quality and a number of weeks to save, or both null to go back to the cycle. */
export type FocusChoice = Schemas['Focus']
