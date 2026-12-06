import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { mount } from '@vue/test-utils'

import i18n from '@/i18n'
import TimeChart, { type ChartSeries } from '@/features/trainingStatus/components/TimeChart.vue'
import {
  axisMargin,
  MAX_AXIS_MARGIN,
  MIN_AXIS_MARGIN,
  niceStep,
} from '@/features/trainingStatus/utils/chartAxis'
import { chartReading } from '@/features/trainingStatus/utils/chartReading'
import { toTime } from '@/features/trainingStatus/utils/format'

const TIMES = ['2026-12-04', '2026-12-05', '2026-12-06'].map(toTime)
const KM = (value: number) => `${value} km`
const FULL: ChartSeries = {
  key: 'full',
  label: 'Full',
  color: 'red',
  type: 'line',
  values: [1, 2, 3],
}
const EARLY: ChartSeries = {
  key: 'early',
  label: 'Early',
  color: 'blue',
  type: 'bars',
  values: [5, null, null],
}
const BAND: ChartSeries = {
  key: 'band',
  label: 'Band',
  color: 'red',
  type: 'band',
  values: [1, 2, 3],
  silent: true,
}

class NoResize {
  observe() {}
  disconnect() {}
}

function date(time: number): string {
  return new Date(time).toLocaleDateString(i18n.global.locale.value, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  })
}

describe('the point written above a time chart', () => {
  it('is the last one at rest, a series without value there reading a dash', () => {
    const reading = chartReading(TIMES, [FULL, EARLY, BAND], null, KM, 'en')

    expect(reading?.index).toBe(2)
    expect(reading?.rows.map((row) => [row.key, row.value])).toEqual([
      ['full', '3 km'],
      ['early', '–'],
    ])
  })

  it('is the touched one under the finger', () => {
    const reading = chartReading(TIMES, [FULL, EARLY], 0, KM, 'en')

    expect(reading?.index).toBe(0)
    expect(reading?.rows.map((row) => row.value)).toEqual(['1 km', '5 km'])
  })

  it('is the last one when the finger rests past the end of shorter data', () => {
    expect(chartReading(TIMES, [FULL], 5, KM, 'en')?.rows[0]?.value).toBe('3 km')
  })

  it('is nothing on an empty chart', () => {
    expect(chartReading([], [FULL], null, KM, 'en')).toBeNull()
  })
})

describe('a time chart', () => {
  beforeEach(() => vi.stubGlobal('ResizeObserver', NoResize))
  afterEach(() => vi.unstubAllGlobals())

  function chart(series: ChartSeries[]) {
    return mount(TimeChart, {
      props: { times: TIMES, series, label: 'chart', format: KM },
      global: { plugins: [i18n] },
    })
  }

  function rows(w: ReturnType<typeof chart>): string[][] {
    const items = w.find('[data-chart-reading]').findAll('li')
    return items.map((li) => li.findAll('span:not([aria-hidden])').map((span) => span.text()))
  }

  it('writes the last day and its values above the drawing at rest', () => {
    const w = chart([FULL, EARLY, BAND])
    const header = w.find('[data-chart-reading]')

    expect(header.text()).toContain(date(TIMES[2]!))
    expect(rows(w)).toEqual([
      ['Full', '3 km'],
      ['Early', '–'],
    ])
  })

  it('writes the value of a single series, with no legend beside it', () => {
    const w = chart([FULL])

    expect(rows(w)).toEqual([['Full', '3 km']])
    expect(w.findAll('ul')).toHaveLength(1)
  })

  it('writes the touched day and keeps nothing but the drawing on the plot', async () => {
    const w = chart([FULL, EARLY])
    const plot = w.find('[data-swipe="chart"]')

    await plot.trigger('pointermove', { clientX: 0 })

    expect(w.find('[data-chart-reading]').text()).toContain(date(TIMES[0]!))
    expect(w.find('[data-chart-reading]').text()).toContain('5 km')
    expect(Array.from(plot.element.children, (el) => el.tagName.toLowerCase())).toEqual(['svg'])
  })

  it('keeps each value as wide as its widest, so the header wraps alike under the finger', () => {
    const w = chart([FULL, EARLY])
    const header = w.find('[data-chart-reading]')
    const dateSlot = header.find('span')
    const valueSlots = header.findAll('li').map((li) => li.findAll('span')[2]!)

    expect(valueSlots.map((slot) => slot.text())).toEqual(['3 km', '–'])
    expect(valueSlots.map((slot) => (slot.element as HTMLElement).style.minWidth)).toEqual([
      '4ch',
      '4ch',
    ])
    expect(dateSlot.classes()).toContain('tabular-nums')
    expect((dateSlot.element as HTMLElement).style.minWidth).toBe(
      `${Math.max(...TIMES.map((time) => date(time).length))}ch`,
    )
  })
})

describe('the value axis of a time chart', () => {
  it('rounds the step up, so that four aimed graduations never become ten', () => {
    expect(niceStep(180, 4)).toBe(50)
    expect(niceStep(190.8, 4)).toBe(50)
    expect(niceStep(80, 4)).toBe(20)
    expect(niceStep(9, 4)).toBe(5)
    expect(niceStep(0.3, 4)).toBe(0.1)
  })

  it('leaves room for the longest label only, within the widest margin', () => {
    expect(axisMargin(['0', '5'])).toBeLessThan(axisMargin(['100', '150']))
    expect(axisMargin(['1:30:00'])).toBe(MAX_AXIS_MARGIN)
  })

  it('keeps room for half of the first date label, centred on the left edge of the plot', () => {
    expect(axisMargin(['0'])).toBeGreaterThanOrEqual(MIN_AXIS_MARGIN)
    expect(axisMargin([])).toBeGreaterThanOrEqual(MIN_AXIS_MARGIN)
  })
})

describe('the value axis of a mounted time chart', () => {
  beforeEach(() => vi.stubGlobal('ResizeObserver', NoResize))
  afterEach(() => vi.unstubAllGlobals())

  function axis(values: number[]) {
    const w = mount(TimeChart, {
      props: {
        times: TIMES,
        series: [{ ...FULL, values }],
        label: 'chart',
        zero: true,
      },
      global: { plugins: [i18n] },
    })
    return w.findAll('line.stroke-border')
  }

  it('draws at most five graduations from 0 to 180', () => {
    expect(axis([0, 90, 180]).length).toBeLessThanOrEqual(5)
  })

  it('narrows the left margin for one-digit labels', () => {
    expect(Number(axis([0, 5, 9])[0]!.attributes('x1'))).toBeLessThan(MAX_AXIS_MARGIN)
  })
})
