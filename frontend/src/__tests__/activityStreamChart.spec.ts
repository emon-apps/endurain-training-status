import { computed, ref } from 'vue'
import { mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import type { ChartRenderOptions } from '@/composables/useChartProvider'

import ActivityStreamChart from '@/features/activities/components/ActivityStreamChart.vue'
import { setChartProvider } from '@/composables/useChartProvider'
import { buildSpanStats, buildStreamChart } from '@/features/activities/utils/streams'

import { activityUuid, makeActivity } from './fixtures/activity'

vi.mock('vue-i18n', async (importOriginal) => ({
  ...(await importOriginal<typeof import('vue-i18n')>()),
  useI18n: () => ({ t: (key: string) => key, locale: computed(() => 'en') }),
}))

vi.mock('@/providers', () => ({ useRenderProvidersReady: () => ref(true) }))

describe('ActivityStreamChart', () => {
  it('draws the heart rate smoothed while the figures keep the recorded peak', () => {
    const drawn: ChartRenderOptions[] = []
    setChartProvider({
      name: 'fake-chart',
      mount: (_target, options) => {
        drawn.push(options)
        return { update: (next) => drawn.push(next), destroy: () => {} }
      },
    })
    // Fabricated: an hour at 140 bpm, one sample a second, with a lone 190 in the middle.
    const activity = makeActivity({ activityType: 'run', distance: 10000 })
    const chart = buildStreamChart(
      {
        id: activityUuid(1),
        streamType: 'heart_rate',
        hrZones: null,
        waypoints: Array.from({ length: 3601 }, (_, i) => ({
          time: 1_700_000_000 + i,
          hr: i === 1800 ? 190 : 140,
        })),
      },
      activity,
      'metric',
      (unit) => unit,
    )
    if (!chart) {
      throw new Error('no chart built')
    }
    const recorded = chart.render.series[0]?.data ?? []
    const copy = [...recorded]

    mount(ActivityStreamChart, {
      props: {
        title: 'Heart rate',
        metric: chart.metric,
        render: chart.render,
        times: chart.times,
      },
    })

    const engine = drawn[drawn.length - 1]?.series[0]?.data ?? []
    expect(engine).not.toBe(recorded)
    expect(engine).toHaveLength(recorded.length)
    expect(Math.max(...engine)).toBeLessThan(150)
    expect(recorded).toEqual(copy)
    const whole = { start: chart.times[0] ?? 0, end: chart.times[chart.times.length - 1] ?? 0 }
    expect(buildSpanStats(chart, [whole], activity, 'metric')).toContainEqual({
      labelKey: 'activities.metrics.maxHr',
      value: '190',
      unit: 'bpm',
    })
  })
})

describe('ActivityStreamChart scale', () => {
  /** Mounts a chart of `streamType` through a fake engine and returns what it was last given. */
  function drawStream(
    streamType: 'pace' | 'heart_rate' | 'power',
    sample: (i: number) => Record<string, number>,
  ) {
    const drawn: ChartRenderOptions[] = []
    setChartProvider({
      name: 'fake-chart',
      mount: (_target, options) => {
        drawn.push(options)
        return { update: (next) => drawn.push(next), destroy: () => {} }
      },
    })
    const chart = buildStreamChart(
      {
        id: activityUuid(1),
        streamType,
        hrZones: null,
        waypoints: Array.from({ length: 3601 }, (_, i) => ({
          time: 1_700_000_000 + i,
          ...sample(i),
        })),
      },
      makeActivity({ activityType: 'run', distance: 10000 }),
      'metric',
      (unit) => unit,
    )
    if (!chart) {
      throw new Error('no chart built')
    }
    const wrapper = mount(ActivityStreamChart, {
      props: { title: streamType, metric: chart.metric, render: chart.render, times: chart.times },
    })
    return { wrapper, last: () => drawn[drawn.length - 1] }
  }

  // Fabricated: an hour at 0.27 to 0.33 s/m, stopped a minute at the half hour (1.1 s/m).
  const pace = (i: number) => ({
    pace: i >= 1800 && i < 1860 ? 1.1 : 0.27 + 0.06 * (Math.abs((i % 240) - 120) / 120),
  })

  it('bounds the slow side of a pace from what is on screen, back again after a zoom', async () => {
    const { wrapper, last } = drawStream('pace', pace)
    const whole = last()?.yBounds
    expect(whole?.max).toBeLessThan(500)
    expect(whole?.min).toBeUndefined()

    await wrapper.setProps({ zoomSpan: { start: 1_700_001_750, end: 1_700_001_910 } })
    expect(last()?.yBounds?.max).toBeGreaterThan(1000)

    await wrapper.setProps({ zoomSpan: null })
    expect(last()?.yBounds).toEqual(whole)
  })

  it.each([
    ['heart_rate', (i: number) => ({ hr: i >= 1800 && i < 1860 ? 90 : 150 })],
    ['power', (i: number) => ({ power: i >= 1800 && i < 1860 ? 0 : 250 })],
  ] as const)('leaves the scale of %s free', (streamType, sample) => {
    const { last } = drawStream(streamType, sample)

    expect(last()?.yBounds).toBeUndefined()
  })
})
