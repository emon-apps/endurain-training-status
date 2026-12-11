import type { Schemas } from '@/types'

/** Strava client-credentials body (snake_case wire shape). */
export type StravaClientDto = Schemas['StravaClientCredentials']

/** Strava authorization-code callback body (snake_case wire shape). */
export type StravaLinkDto = Schemas['StravaLinkRequest']
export type StravaStateDto = Schemas['StravaState']

/** Where a queued Strava gear sync or unlink is, as the status endpoint reports it. */
export type StravaSyncStatus = Schemas['StravaSyncStatus']

/** Garmin Connect login body. */
export type GarminLoginDto = Schemas['GarminLogin']

/** Garmin Connect MFA-code body. */
export type GarminMfaDto = Schemas['MFARequest']

/** Where a Garmin Connect link attempt is, as the status endpoint reports it. */
export type GarminLinkStatus = Schemas['GarminLinkStatus']

/** Where a queued Garmin Connect gear or health sync is, as the status endpoint reports it. */
export type GarminSyncStatus = Schemas['GarminSyncStatus']

/** A session sent to the Garmin Connect calendar, `current` while it is still the one planned. */
export type SentWorkout = Schemas['SentWorkoutRead']

/** One page of the sessions sent from today to Sunday. */
export type SentWorkoutPage = Schemas['Page_SentWorkoutRead_']

/** The session of a day sent to the Garmin Connect calendar. */
export type WorkoutSendDto = Schemas['WorkoutSendRequest']

/** What a watch send holds: the day's run, or strength session A or B. */
export type WorkoutKind = WorkoutSendDto['kind']

/** A queued activity sync of a date range (`activity_refresh`), as `POST /garmin/activities` and `POST /strava/activities` answer it. */
export type ActivityRefreshJob = Schemas['ActivityIngestionJobRead']

/** The clean credentials the Strava connect dialog collects. */
export interface StravaClientInput {
  clientId: number
  clientSecret: string
}

/** The clean credentials the Garmin Connect login dialog collects. */
export interface GarminLoginInput {
  username: string
  password: string
  /** Whether to authenticate against Garmin's China region (connect.garmin.cn). */
  isCn: boolean
}

/** An inclusive start/end date window, each formatted `YYYY-MM-DD`. */
export interface DateRange {
  startDate: string
  endDate: string
}
