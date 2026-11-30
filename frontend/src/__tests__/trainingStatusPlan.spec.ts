import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiFetch } from '@/services/http'
import {
  cancelMove,
  fetchFatigueRating,
  fetchSettings,
  fetchTrainingStatus,
  moveSession,
  saveEffortFlag,
  saveFatigueRating,
  saveRaceFlag,
  saveSessionDays,
  saveSettings,
} from '@/features/trainingStatus/services/trainingStatus'

vi.mock('@/services/http', () => ({
  apiFetch: vi.fn<typeof apiFetch>(),
}))

describe('the week plan the athlete arranges', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
    vi.mocked(apiFetch).mockResolvedValue(undefined)
  })

  it('saves the preferred days against the version it read, which stays out of the body', async () => {
    await saveSessionDays({ vo2max: 1, threshold: null, hills: 3, version: 0 })

    expect(apiFetch).toHaveBeenCalledWith('/training_status/session-days', {
      method: 'PUT',
      headers: { 'If-Match': '"0"' },
      body: JSON.stringify({ vo2max: 1, threshold: null, hills: 3 }),
    })
  })

  it('reads the easy heart rate setting and saves it against the version it read', async () => {
    await fetchSettings()
    await saveSettings({ easy_hr: 142 }, 3)
    await saveSettings({ easy_hr: null }, 4)

    expect(apiFetch).toHaveBeenNthCalledWith(1, '/training_status/settings', { signal: undefined })
    expect(apiFetch).toHaveBeenNthCalledWith(2, '/training_status/settings', {
      method: 'PUT',
      headers: { 'If-Match': '"3"' },
      body: JSON.stringify({ easy_hr: 142 }),
    })
    expect(apiFetch).toHaveBeenNthCalledWith(3, '/training_status/settings', {
      method: 'PUT',
      headers: { 'If-Match': '"4"' },
      body: JSON.stringify({ easy_hr: null }),
    })
  })

  it("reads a day's fatigue rating and rates or clears that day against the version it read", async () => {
    await fetchFatigueRating('2026-11-29')
    await saveFatigueRating('2026-11-29', 4, 0)
    await saveFatigueRating('2026-11-29', null, 1)

    expect(apiFetch).toHaveBeenNthCalledWith(1, '/training_status/fatigue/2026-11-29', {
      signal: undefined,
    })
    expect(apiFetch).toHaveBeenNthCalledWith(2, '/training_status/fatigue/2026-11-29', {
      method: 'PUT',
      headers: { 'If-Match': '"0"' },
      body: JSON.stringify({ rating: 4 }),
    })
    expect(apiFetch).toHaveBeenNthCalledWith(3, '/training_status/fatigue/2026-11-29', {
      method: 'PUT',
      headers: { 'If-Match': '"1"' },
      body: JSON.stringify({ rating: null }),
    })
  })

  it('flags a run as a race, then keeps it out of the efforts, each against the version of the run', async () => {
    const run = '0b7a0c1e-0000-4000-8000-000000000103'
    await saveRaceFlag(run, true, 3)
    await saveEffortFlag(run, true, 4)

    expect(apiFetch).toHaveBeenNthCalledWith(1, `/training_status/activities/${run}/race`, {
      method: 'PUT',
      headers: { 'If-Match': '"3"' },
      body: JSON.stringify({ is_race: true }),
    })
    expect(apiFetch).toHaveBeenNthCalledWith(2, `/training_status/activities/${run}/effort`, {
      method: 'PUT',
      headers: { 'If-Match': '"4"' },
      body: JSON.stringify({ ignored: true }),
    })
  })

  it('moves a session by its role and puts it back by the move id', async () => {
    await moveSession('long', '2026-12-05')
    await cancelMove('0b7a0c1e-0000-4000-8000-0000000000f3')

    expect(apiFetch).toHaveBeenNthCalledWith(1, '/training_status/moves', {
      method: 'POST',
      body: JSON.stringify({ role: 'long', day: '2026-12-05' }),
    })
    expect(apiFetch).toHaveBeenNthCalledWith(
      2,
      '/training_status/moves/0b7a0c1e-0000-4000-8000-0000000000f3/cancel',
      { method: 'POST' },
    )
  })

  it('reads a body from before moves existed as a week with none', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce({ suggestion: { day: '2026-11-27', days: [] } })

    const status = await fetchTrainingStatus()

    expect(status.suggestion?.moves).toEqual([])
  })
})
