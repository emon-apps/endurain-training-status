import { describe, expect, it, vi } from 'vitest'

import { downloadWeekCalendar } from '@/features/trainingStatus/services/trainingStatus'
import { apiFetch } from '@/services/http'

vi.mock('@/services/http', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/services/http')>()),
  apiFetch: vi.fn<typeof apiFetch>(),
}))

describe('the week calendar service', () => {
  it('requests the week as a blob', async () => {
    const blob = new Blob(['BEGIN:VCALENDAR'], { type: 'text/calendar' })
    vi.mocked(apiFetch).mockResolvedValue(blob)

    const result = await downloadWeekCalendar()

    expect(apiFetch).toHaveBeenCalledWith('/training_status/week/calendar', {
      responseType: 'blob',
    })
    expect(result).toBe(blob)
  })
})
