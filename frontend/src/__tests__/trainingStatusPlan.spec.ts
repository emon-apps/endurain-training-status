import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiFetch } from '@/services/http'
import {
  cancelMove,
  fetchTrainingStatus,
  moveSession,
  saveSessionDays,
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
