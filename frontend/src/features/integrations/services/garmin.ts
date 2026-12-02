import type {
  ActivityRefreshJob,
  DateRange,
  GarminSyncStatus,
  GarminLinkStatus,
  GarminLoginDto,
  GarminLoginInput,
  GarminMfaDto,
  StrengthSlot,
} from '@/features/integrations/types'

import type { StepUpInput, StepUpRequestDto } from '@/features/security/types'

import { apiFetch } from '@/services/http'
import { toStepUpWire } from '@/features/security/services/security'

/**
 * Starts linking a Garmin Connect account. The login runs in the background, so this
 * returns at once; follow the returned job with `useGarminLinkQuery`. When the account has MFA
 * the job turns `mfa_required` and the code goes through {@link submitGarminMfa}.
 *
 * @param input - The Garmin Connect username and password.
 * @returns The queued link job.
 * @throws {HttpError} When the request fails, including 409 while another link is running.
 */
export async function linkGarmin(input: GarminLoginInput): Promise<GarminLinkStatus> {
  const payload: GarminLoginDto = {
    username: input.username,
    password: input.password,
    // Garmin China (connect.garmin.cn) accounts authenticate against a separate
    // region; the dialog's toggle drives this flag.
    is_cn: input.isCn,
  }
  return apiFetch<GarminLinkStatus>('/garmin/link', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

/**
 * Submits the Garmin Connect MFA code the link attempt asked for.
 *
 * @param code - The MFA code from the user's authenticator/SMS.
 * @throws {HttpError} When the request fails.
 */
export async function submitGarminMfa(code: string): Promise<void> {
  const payload: GarminMfaDto = { mfa_code: code }
  await apiFetch('/garmin/mfa', {
    method: 'POST',
    body: JSON.stringify(payload),
    responseType: 'void',
  })
}

/**
 * Kicks off a background import of Garmin Connect activities in the given window.
 *
 * @param range - The inclusive date window to import.
 * @returns The queued sync job.
 * @throws {HttpError} When the request fails.
 */
export async function retrieveGarminActivities(range: DateRange): Promise<ActivityRefreshJob> {
  return apiFetch<ActivityRefreshJob>(
    `/garmin/activities?start_date=${encodeURIComponent(range.startDate)}&end_date=${encodeURIComponent(range.endDate)}`,
    { method: 'POST' },
  )
}

/**
 * Kicks off a background import of the user's Garmin Connect gear.
 *
 * @returns The queued sync job.
 * @throws {HttpError} When the request fails, including 409 while a gear sync is running.
 */
export async function retrieveGarminGear(): Promise<GarminSyncStatus> {
  return apiFetch<GarminSyncStatus>('/garmin/gear', { method: 'POST' })
}

/**
 * Kicks off a background import of Garmin Connect health data in the given window.
 *
 * @param range - The inclusive date window to import.
 * @returns The queued sync job.
 * @throws {HttpError} When the request fails, including 409 while a health sync is running.
 */
export async function retrieveGarminHealth(range: DateRange): Promise<GarminSyncStatus> {
  return apiFetch<GarminSyncStatus>(
    `/garmin/health?start_date=${encodeURIComponent(range.startDate)}&end_date=${encodeURIComponent(range.endDate)}`,
    { method: 'POST' },
  )
}

/**
 * Disconnects the user's Garmin Connect account (step-up gated).
 *
 * @param stepUp - The step-up credentials.
 * @throws {HttpError} When the request fails (403 step-up).
 */
export async function unlinkGarmin(stepUp: StepUpInput): Promise<void> {
  await apiFetch('/garmin/unlink', {
    method: 'POST',
    body: JSON.stringify({ step_up: toStepUpWire(stepUp) } satisfies StepUpRequestDto),
    responseType: 'void',
  })
}

/**
 * Sends the run planned for today to the user's Garmin Connect calendar. The send runs in the
 * background; follow the returned job with `useJobQuery`.
 *
 * @returns The queued send, or `null` when the same run is already on the calendar.
 * @throws {HttpError} When the request fails: 400 on a rest or pause day, 409 while a send runs.
 */
export async function sendTodaysWorkout(): Promise<GarminSyncStatus | null> {
  const job = await apiFetch<GarminSyncStatus | undefined>('/garmin/workouts/today', {
    method: 'POST',
  })
  return job ?? null
}

/**
 * Sends strength session A or B planned for today to the user's Garmin Connect calendar. The send
 * runs in the background; follow the returned job with `useJobQuery`.
 *
 * @param slot - The session to send.
 * @returns The queued send, or `null` when the same session is already on the calendar.
 * @throws {HttpError} When the request fails: 400 when the session is not today or is done, 409
 *   while a send runs.
 */
export async function sendTodaysStrength(slot: StrengthSlot): Promise<GarminSyncStatus | null> {
  const path = `/garmin/workouts/today/strength/${slot}`
  const job = await apiFetch<GarminSyncStatus | undefined>(path, { method: 'POST' })
  return job ?? null
}
