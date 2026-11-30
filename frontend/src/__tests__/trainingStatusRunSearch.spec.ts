import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiFetch } from '@/services/http'
import { searchRuns } from '@/features/trainingStatus/services/trainingStatus'
import { runSearchFilters } from '@/features/trainingStatus/utils/runSearch'

vi.mock('@/services/http', () => ({
  apiFetch: vi.fn<typeof apiFetch>(),
}))

describe('what is typed in the run search', () => {
  it('reads a full date as that day', () => {
    expect(runSearchFilters('2025-04-06')).toEqual({
      start_date: '2025-04-06',
      end_date: '2025-04-06',
    })
  })

  it('reads a month as its first to its last day', () => {
    expect(runSearchFilters('2025-04')).toEqual({
      start_date: '2025-04-01',
      end_date: '2025-04-30',
    })
    expect(runSearchFilters('2024-02')).toEqual({
      start_date: '2024-02-01',
      end_date: '2024-02-29',
    })
    expect(runSearchFilters('2025-02')).toEqual({
      start_date: '2025-02-01',
      end_date: '2025-02-28',
    })
  })

  it('reads a year as the whole year', () => {
    expect(runSearchFilters(' 2024 ')).toEqual({ start_date: '2024-01-01', end_date: '2024-12-31' })
  })

  it('reads anything else as a part of the name', () => {
    expect(runSearchFilters(' Semi de Paris ')).toEqual({ name_contains: 'Semi de Paris' })
    expect(runSearchFilters('10 km de Paris 2024')).toEqual({
      name_contains: '10 km de Paris 2024',
    })
  })

  it('reads an incomplete or impossible date as a part of the name', () => {
    expect(runSearchFilters('2026-1')).toEqual({ name_contains: '2026-1' })
    expect(runSearchFilters('2026-13')).toEqual({ name_contains: '2026-13' })
    expect(runSearchFilters('2025-02-29')).toEqual({ name_contains: '2025-02-29' })
    expect(runSearchFilters('1234')).toEqual({ name_contains: '1234' })
    expect(runSearchFilters('9999')).toEqual({ name_contains: '9999' })
    expect(runSearchFilters('2025-00')).toEqual({ name_contains: '2025-00' })
  })
})

describe('the run search request', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
  })

  it('asks for the twenty newest matching runs and returns them', async () => {
    const run = { activity_id: 'a', name: 'Semi de Paris' }
    vi.mocked(apiFetch).mockResolvedValue({
      items: [run],
      total: 31,
      page: 1,
      num_records: 20,
      next: 2,
    })

    const runs = await searchRuns(' Semi de Paris ')

    expect(vi.mocked(apiFetch).mock.calls[0]?.[0]).toBe(
      '/training_status/activities?name_contains=Semi+de+Paris&num_records=20',
    )
    expect(runs).toEqual([run])
  })

  it('sends a typed month as its days, not as a name', async () => {
    vi.mocked(apiFetch).mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      num_records: 20,
      next: null,
    })

    await searchRuns('2025-02')

    expect(vi.mocked(apiFetch).mock.calls[0]?.[0]).toBe(
      '/training_status/activities?start_date=2025-02-01&end_date=2025-02-28&num_records=20',
    )
  })
})
