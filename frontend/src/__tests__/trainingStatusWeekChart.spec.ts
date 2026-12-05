import { describe, expect, it } from 'vitest'

import { mount } from '@vue/test-utils'

import type { SuggestedDay, SuggestionDoneDay } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import WeekChart from '@/features/trainingStatus/components/WeekChart.vue'
import { formatNumber } from '@/features/trainingStatus/utils/format'
import type { WeekDay } from '@/features/trainingStatus/utils/suggestion'

const DAY = '2026-11-30'
const KM = formatNumber(8, 1)

function plan(kind: SuggestedDay['kind'], fields: Partial<SuggestedDay> = {}): SuggestedDay {
  return {
    day: DAY,
    is_done: false,
    kind,
    minutes: 40,
    load: 60,
    optional: false,
    session: null,
    distance_km: null,
    km: 8,
    reasons: [],
    ...fields,
  }
}

function done(hard: boolean): SuggestionDoneDay {
  return { day: DAY, load: 60, minutes: 40, km: 8, hard }
}

function bar(day: Omit<WeekDay, 'day' | 'today'> & { today?: boolean }) {
  const w = mount(WeekChart, {
    props: { days: [{ day: DAY, today: false, ...day }], metric: 'km', label: 'chart' },
    global: { plugins: [i18n] },
  })
  const column = w.find('figure > div > div')
  const inner = column.findAll('div')
  const classes = inner[inner.length - 1]!.classes()
  return { classes, text: column.text() }
}

const FILLS = ['bg-brand', 'bg-effort', 'bg-info', 'bg-goal']
const COLOURED = /^(bg|border)-(brand|effort|info|goal)/

describe('a bar of the week chart', () => {
  it.each([
    ['easy', 'border-brand', 'bg-brand'],
    ['quality', 'border-effort', 'bg-effort'],
    ['long', 'border-info', 'bg-info'],
    ['race', 'border-goal', 'bg-goal'],
  ] as const)('to come, of kind %s, is an outline of its colour', (kind, outline, fill) => {
    const { classes, text } = bar({ plan: plan(kind) })

    expect(classes).toContain(outline)
    expect(classes).toContain('border-2')
    expect(classes).not.toContain('border-dashed')
    expect(classes.filter((c) => c.startsWith(fill))).toEqual([])
    expect(classes.filter((c) => COLOURED.test(c))).toEqual([outline])
    expect(text).toBe(`≈\u00a0${KM}`)
  })

  it('optional and not run, is a dashed grey outline', () => {
    const { classes, text } = bar({ plan: plan('easy', { optional: true }) })

    expect(classes).toContain('border-dashed')
    expect(classes).toContain('border-2')
    expect(classes).toContain('border-muted-foreground')
    expect(classes.filter((c) => c.includes('brand'))).toEqual([])
    expect(classes.filter((c) => COLOURED.test(c))).toEqual([])
    expect(text).toBe(`≈\u00a0${KM}`)
  })

  it.each([
    [false, 'bg-brand'],
    [true, 'bg-effort'],
  ])('run (hard: %s), is filled with its colour', (hard, fill) => {
    const { classes, text } = bar({ done: done(hard), plan: plan('easy') })

    expect(classes).toContain(fill)
    expect(classes.filter((c) => c.startsWith('border'))).toEqual([])
    expect(text).toBe(KM)
  })

  it.each([
    [false, 'bg-brand'],
    [true, 'bg-effort'],
  ])('run today on an optional plan (hard: %s), is filled with its colour', (hard, fill) => {
    const { classes, text } = bar({
      today: true,
      done: done(hard),
      plan: plan('easy', { optional: true }),
    })

    expect(classes).toContain(fill)
    expect(classes.filter((c) => c.startsWith('border'))).toEqual([])
    expect(text).toBe(KM)
  })

  it.each([
    ['only the plan kept for it', { planned: plan('quality') }],
    ['the plan kept for a race', { planned: plan('race') }],
    ['nothing', {}],
  ])('holding %s, is the neutral mark', (_, day) => {
    const { classes, text } = bar(day)

    expect(classes).toContain('bg-muted')
    expect(classes.filter((c) => c.startsWith('border'))).toEqual([])
    expect(classes.filter((c) => FILLS.some((f) => c.startsWith(f)))).toEqual([])
    expect(text).toBe('')
  })

  it('a rest day to come, is the neutral mark', () => {
    const { classes } = bar({ plan: plan('rest', { km: null, load: 0 }) })

    expect(classes).toContain('bg-muted')
    expect(classes.filter((c) => c.startsWith('border'))).toEqual([])
  })
})
