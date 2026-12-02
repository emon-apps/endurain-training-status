import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it, vi } from 'vitest'

import { mount } from '@vue/test-utils'
import { defineComponent, ref } from 'vue'

import gaugesSource from '@/features/trainingStatus/components/BalanceGauges.vue?raw'
import verdictsSource from '@/features/trainingStatus/utils/verdicts.ts?raw'

import type {
  Balance,
  DataFlag,
  StatusLabel,
  SuggestedDay,
  SuggestedSession,
  Suggestion,
  SuggestionGoal,
  SuggestionWeek,
} from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import BalanceGauges from '@/features/trainingStatus/components/BalanceGauges.vue'
import TrainingStatusLoadView from '@/features/trainingStatus/views/TrainingStatusLoadView.vue'
import TrainingStatusPredictionsView from '@/features/trainingStatus/views/TrainingStatusPredictionsView.vue'
import TrainingStatusSessionView from '@/features/trainingStatus/views/TrainingStatusSessionView.vue'

import { flagLabels } from '@/features/trainingStatus/utils/flags'
import {
  formatPaceKm,
  formatPercent,
  formatPredicted,
  formatSeconds,
} from '@/features/trainingStatus/utils/format'

import {
  dayTone,
  isDayRun,
  sessionPhases,
  sessionProfile,
  weekDays,
  weekTotals,
} from '@/features/trainingStatus/utils/suggestion'
import { canSendToWatch, goalTimes, serverGoalErrors } from '@/features/trainingStatus/utils/goal'
import { HttpError } from '@/services/http'

vi.mock('@/features/auth/composables/useCurrentUser', () => ({
  useCurrentUser: () => ({ data: ref({ isGarminConnectLinked: true }) }),
}))
vi.mock('@/features/trainingStatus/composables/useTrainingStatus', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  useRaceFlagMutation: () => ({ isPending: ref(false), mutate: () => {} }),
  useEffortFlagMutation: () => ({ isPending: ref(false), mutate: () => {} }),
  useRunSearchQuery: () => ({ data: ref([]) }),
  useSettingsQuery: () => ({ data: ref({ easy_hr: null, version: 1 }) }),
  useSettingsMutation: () => ({
    isPending: ref(false),
    isError: ref(false),
    error: ref(null),
    mutate: () => {},
  }),
}))
import { reasonParams, statusTone } from '@/features/trainingStatus/utils/verdicts'

function status(fields: Partial<StatusLabel>): StatusLabel {
  return {
    code: 'productive',
    reasons: [],
    confidence: 'high',
    caution: false,
    tone: 'ok',
    ...fields,
  }
}

describe('training status display helpers', () => {
  it('keeps the everyday colour of a status until the engine raises the tone', () => {
    expect(statusTone(status({}))).toBe('good')
    expect(statusTone(status({ code: 'maintaining' }))).toBe('neutral')
    expect(statusTone(status({ tone: 'watch', caution: true }))).toBe('warn')
    expect(statusTone(status({ code: 'possible_illness', tone: 'alert' }))).toBe('alert')
  })

  it('quotes in a reason only the figures the engine sent', () => {
    const rules = {
      load_high: 0.25,
      load_low: 0.25,
      load_very_low: 0.3,
      very_low_days: 14,
      trend_up: 0.05,
      trend_down: 0.1,
      idle_days: 14,
      break_days: 10,
      hold_days: 3,
      sleep_deficit_minutes: 30,
      fatigue_high: 4,
    }
    const basis = { day: '2026-10-04', long_change: -0.12, short_ratio: 1.41 }
    const label = status({ rules, basis })
    expect(reasonParams(label, 'sleep_below_usual')).toEqual({ minutes: 30 })
    expect(reasonParams(label, 'after_break')).toEqual({ days: 10 })
    expect(reasonParams(label, 'status_held')).toEqual({ days: 3 })
    expect(String(reasonParams(label, 'load_falling').percent)).toContain('12')
    expect(String(reasonParams(label, 'load_above_usual').percent)).toContain('41')
    expect(reasonParams(label, 'hrv_outside_range')).toEqual({})
    expect(reasonParams(status({ rules }), 'load_rising')).toEqual({})
    expect(reasonParams(status({}), 'load_rising')).toEqual({})
  })

  it('labels the data faults it is given, without filtering them again', () => {
    const flags: DataFlag[] = [
      { channel: 'speed', name: 'stride', seconds: 265 },
      { channel: 'hr', name: 'spike', seconds: 25 },
    ]
    const seen: string[] = []
    const labels = flagLabels(flags, (key, named) => {
      seen.push(key)
      return String(named.time)
    })
    expect(seen).toEqual([
      'trainingStatus.data.flags.speed.stride',
      'trainingStatus.data.flags.hr.spike',
    ])
    expect(labels).toEqual(['4\u00a0min', '25\u00a0s'])
  })

  it('writes short stretches in seconds, then minutes and seconds', () => {
    expect(formatSeconds(45)).toBe('45\u00a0s')
    expect(formatSeconds(65)).toBe('1\u00a0min\u00a005')
    expect(formatSeconds(600)).toBe('10\u00a0min\u00a000')
  })

  it('writes a predicted time no finer than it is known', () => {
    expect(formatPredicted(10760, 'marathon')).toBe('2\u00a0h\u00a059')
    expect(formatPredicted(4893, 'half')).toBe('1\u00a0h\u00a022')
    expect(formatPredicted(1073, '5k')).toBe('17:55')
    expect(formatPredicted(2227, '10k')).toBe('37:05')
  })

  it('keeps a figure and its unit on one line', () => {
    expect(formatPaceKm(228)).toBe('3:48\u00a0/km')
    expect(formatPercent(0.62)).toMatch(/^62\u00a0%$/)
  })
})

/** Numbers written in a source, comments and strings left out. */
function literals(source: string): string[] {
  const code = source
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/\/\/.*$/gm, '')
    .replace(/'[^'\n]*'|"[^"\n]*"/g, "''")
    .replace(/`(?:[^`$]|\$(?!\{))*`/g, "''")
  return [...new Set(code.match(/(?<![\w.])\d+(?:\.\d+)?\b/g) ?? [])].sort()
}

describe('training status screens hold no rule of their own', () => {
  it('judges nothing by a figure in the verdict helpers', () => {
    // 1 only turns a ratio into a change
    expect(literals(verdictsSource)).toEqual(['1'])
  })

  it('keeps to drawing figures in the balance gauges', () => {
    const script = gaugesSource.slice(0, gaugesSource.indexOf('</script>'))
    // percent scale, mid-bar mark and the margins that keep a marker inside its bar
    expect(literals(script)).toEqual(['100', '2', '50', '98'])
  })

  it('spots a threshold slipped into a source', () => {
    expect(literals("if (share > 0.8) return 'x1' // 42\nconst a = b[0] + `n${c + 7}`")).toEqual([
      '0',
      '0.8',
      '7',
    ])
  })
})

const VO2MAX: SuggestedSession = {
  type: 'vo2max',
  main: true,
  reps: 6,
  rep_seconds: 90,
  recovery_seconds: 90,
  pace_slow: 214,
  pace_fast: 205,
  warmup_seconds: 1110,
  cooldown_seconds: 600,
  seconds: 2700,
}

function planned(day: string, fields: Partial<SuggestedDay> = {}): SuggestedDay {
  return {
    day,
    is_done: false,
    kind: 'easy',
    minutes: 30,
    load: 40,
    optional: false,
    session: null,
    distance_km: null,
    km: 5.4,
    reasons: [],
    ...fields,
  }
}

describe('the day and the week as the engine sent them', () => {
  it('lays a session out as warm-up, repetitions with the recoveries between them, cool-down', () => {
    const phases = sessionPhases(VO2MAX)
    expect(phases.map((p) => p.kind)).toEqual([
      'warmup',
      ...Array.from({ length: 5 }, () => ['work', 'recovery']).flat(),
      'work',
      'cooldown',
    ])
    expect(phases.reduce((sum, p) => sum + p.seconds, 0)).toBe(VO2MAX.seconds)
  })

  it('draws a session on a speed scale with the paces it uses on its axis', () => {
    const { bars, ticks } = sessionProfile(VO2MAX, 331)
    const work = bars.find((b) => b.kind === 'work')!
    const warmup = bars.find((b) => b.kind === 'warmup')!
    const jog = bars.find((b) => b.kind === 'recovery')!
    expect(work.height).toBeCloseTo(205 / 209.5)
    expect(warmup.height).toBeCloseTo(205 / 331)
    expect(jog.paced).toBe(false)
    expect(jog.height).toBeLessThan(warmup.height)
    expect(ticks).toEqual([
      { paces: [331], height: warmup.height },
      { paces: [214, 205], height: work.height },
    ])
  })

  it('writes no pace for a climb run by feel', () => {
    const hills = { ...VO2MAX, type: 'hills' as const, pace_slow: null, pace_fast: null }
    const { bars, ticks } = sessionProfile(hills, 331)
    expect(bars.filter((b) => b.kind === 'work').every((b) => !b.paced && b.height === 1)).toBe(
      true,
    )
    expect(ticks).toEqual([{ paces: [331], height: 0.75 }])
  })

  it('puts the days already behind before the days ahead, Monday to Sunday', () => {
    const suggestion = {
      day: '2026-11-27',
      week: {
        start: '2026-11-23',
        done_days: ['23', '24', '25', '26'].map((d) => ({
          day: `2026-11-${d}`,
          load: 50,
          minutes: 40,
          km: 8,
          hard: d === '24',
        })),
      },
      days: [
        planned('2026-11-27', { kind: 'quality', session: VO2MAX }),
        planned('2026-11-28'),
        planned('2026-11-29'),
      ],
    } as Suggestion
    const week = weekDays(suggestion)
    expect(week.map((d) => d.day.slice(-2))).toEqual(['23', '24', '25', '26', '27', '28', '29'])
    expect(week.map((d) => d.today)).toEqual([false, false, false, false, true, false, false])
    expect(week[1]!.done?.hard).toBe(true)
    expect(week[4]!.plan?.session).toBe(VO2MAX)
    expect(week[4]!.done).toBeUndefined()
  })

  it('counts a run already recorded today as done, beside what was suggested', () => {
    const suggestion = {
      day: '2026-11-27',
      week: { start: '2026-11-23', done_days: [] },
      days: [planned('2026-11-27', { kind: 'quality', session: VO2MAX })],
      done_today: { load: 120, minutes: 47, km: 9.4, hard: true },
    } as unknown as Suggestion
    const [today] = weekDays(suggestion)
    expect(today!.done).toEqual({ day: '2026-11-27', load: 120, minutes: 47, km: 9.4, hard: true })
    expect(today!.plan?.session).toBe(VO2MAX)
  })

  it('marks as run only a day that holds a recorded run with distance', () => {
    const ran = { load: 50, minutes: 40, km: 8, hard: false }
    const idle = { load: 0, minutes: 0, km: 0, hard: false }
    const past = '2026-11-24'
    const today = '2026-11-27'
    const ahead = '2026-11-28'
    const ranToday = { day: today, ...ran }
    const quality = planned(ahead, { kind: 'quality', session: VO2MAX })
    const optional = planned(ahead, { optional: true })
    expect(isDayRun({ day: past, today: false, done: { day: past, ...ran } })).toBe(true)
    expect(isDayRun({ day: today, today: true, plan: planned(today), done: ranToday })).toBe(true)
    expect(isDayRun({ day: past, today: false, done: { day: past, ...idle } })).toBe(false)
    expect(isDayRun({ day: today, today: true, plan: planned(today) })).toBe(false)
    expect(isDayRun({ day: ahead, today: false, plan: planned(ahead) })).toBe(false)
    expect(isDayRun({ day: ahead, today: false, plan: quality })).toBe(false)
    expect(isDayRun({ day: ahead, today: false, plan: optional })).toBe(false)
  })

  it('puts a run recorded today in place of its suggestion in the totals of the week', () => {
    const suggestion = {
      day: '2026-11-25',
      week: {
        start: '2026-11-23',
        done: 100,
        projected: 300,
        projected_km: 40,
        done_days: [
          { day: '2026-11-23', load: 60, minutes: 40, km: 8, hard: false },
          { day: '2026-11-24', load: 40, minutes: 30, km: 6, hard: false },
        ],
      },
      days: [
        planned('2026-11-25', { load: 50, km: 9 }),
        planned('2026-11-26', { load: 150, km: 17 }),
      ],
      done_today: { load: 70, minutes: 60, km: 11, hard: false },
    } as unknown as Suggestion
    expect(weekTotals(suggestion)).toEqual({
      doneKm: 25,
      doneLoad: 170,
      projectedKm: 42,
      projectedLoad: 320,
    })
  })
})

const HALF: SuggestionGoal = {
  kind: 'half',
  day: '2026-12-20',
  days_left: 20,
  phase: 'taper',
  expected_seconds: 5520,
  low_seconds: 5340,
  high_seconds: 5760,
}

describe('the race day', () => {
  it('has its own colour, planned and once run', () => {
    const race = planned('2026-12-20', { kind: 'race', distance_km: 21.0975, km: 21.1 })
    expect(dayTone({ day: race.day, today: true, plan: race })).toBe('race')
    const ran = { day: race.day, load: 300, minutes: 92, km: 21.2, hard: true }
    expect(dayTone({ day: race.day, today: true, plan: race, done: ran })).toBe('race')
    expect(dayTone({ day: race.day, today: true, plan: planned(race.day), done: ran })).toBe(
      'quality',
    )
  })

  it('sends nothing to the watch on the race day, as on a rest day', () => {
    expect(canSendToWatch(planned('2026-12-20', { kind: 'race' }))).toBe(false)
    expect(canSendToWatch(planned('2026-12-20', { kind: 'rest' }))).toBe(false)
    expect(canSendToWatch(planned('2026-12-20', { kind: 'long' }))).toBe(true)
    expect(canSendToWatch(planned('2026-12-20', { kind: 'long', is_done: true }))).toBe(false)
  })

  it('gives the predicted time of a road race with its range, and none for a trail', () => {
    expect(goalTimes(HALF)).toEqual({
      time: '1\u00a0h\u00a032',
      low: '1\u00a0h\u00a029',
      high: '1\u00a0h\u00a036',
    })
    expect(
      goalTimes({
        ...HALF,
        kind: '10k',
        expected_seconds: 2400,
        low_seconds: 2350,
        high_seconds: 2460,
      }),
    ).toEqual({
      time: '40:00',
      low: '39:10',
      high: '41:00',
    })
    expect(goalTimes({ ...HALF, kind: 'trail' })).toBeNull()
    expect(
      goalTimes({ ...HALF, expected_seconds: null, low_seconds: null, high_seconds: null }),
    ).toBeNull()
  })

  it('names the fields a refusal points at, and none when it points at the whole race', () => {
    const refused = (field: string) =>
      new HttpError(
        422,
        'Unprocessable Content',
        null,
        'urn:endurain:error:validation-failed',
        null,
        [{ field, message: 'x', type: 'value_error' }],
      )
    expect(serverGoalErrors(refused('body.ascent_m'))).toEqual({ ascent: true })
    expect(serverGoalErrors(refused('body.distance_m'))).toEqual({ distance: true })
    expect(serverGoalErrors(refused('body'))).toEqual({})
    expect(serverGoalErrors(new HttpError(412, 'Precondition Failed'))).toBeNull()
  })
})

/** The wording helpers, run inside a component as they would be on a screen. */
function suggestionText(): ReturnType<typeof useSuggestionText> {
  let text!: ReturnType<typeof useSuggestionText>
  mount(
    defineComponent({
      setup() {
        text = useSuggestionText()
        return () => null
      },
    }),
    { global: { plugins: [i18n] } },
  )
  return text
}

describe('the weeks before the race', () => {
  const week: SuggestionWeek = {
    start: '2026-11-30',
    done_days: [],
    block: 'threshold',
    block_week: 2,
  }

  it('names the phase instead of the block while the race sets the sessions', () => {
    const text = suggestionText()
    expect(text.block(week, { ...HALF, phase: 'specific' })).toBe('Specific preparation')
    expect(text.block(week, { ...HALF, phase: 'general' })).toBe('Threshold block, week 2 of 4')
    expect(text.block(week, null)).toBe('Threshold block, week 2 of 4')
  })

  it('names the race by its kind and day, the days left and the phase', () => {
    const text = suggestionText()
    expect(text.goalLine({ ...HALF, phase: 'specific', days_left: 45 })).toBe(
      'Half marathon on Dec 20 · 45 days to go · specific preparation',
    )
    expect(text.goalLine({ ...HALF, phase: 'after', days_left: -40 })).toBeNull()
  })
})

describe('the session page', () => {
  function sessionPage(day: SuggestedDay) {
    const data = {
      suggestion: { day: day.day, days: [day], done_today: null, paces: { easy: 330 } },
    }
    return mount(TrainingStatusSessionView, {
      global: {
        plugins: [i18n],
        stubs: {
          StatusGate: { setup: () => ({ data }), template: '<div><slot :data="data" /></div>' },
          RouterLink: true,
          SendToWatch: true,
        },
      },
    })
  }

  it('offers no sending to the watch on the race day', () => {
    const race = planned('2026-12-20', { kind: 'race', distance_km: 21.0975 })
    expect(sessionPage(race).find('send-to-watch-stub').exists()).toBe(false)
    expect(
      sessionPage(planned('2026-12-20', { kind: 'long' }))
        .find('send-to-watch-stub')
        .exists(),
    ).toBe(true)
  })
})

describe('the predictions page', () => {
  const NOTE = 'Counts the progress expected by then, with no guarantee.'

  function predictionsView(
    goal: SuggestionGoal | null,
    accuracy = { races: 0, too_slow: 0, mean_error: null as number | null },
    marathon = { cost: 0, parts: {} as Record<string, number> },
  ) {
    const race = { seconds: 1200, low: 1170, high: 1230, pace: 240 }
    const data = {
      suggestion: { goal },
      races: [],
      predictions: {
        races: { '5k': race, '10k': race, half: race, marathon: race },
        key_sessions: [],
        history: [],
        reference: null,
        reference_age_days: null,
        reference_fresh: false,
        ignored: [],
        gamma_personal: false,
        marathon,
        accuracy,
      },
    }
    return mount(TrainingStatusPredictionsView, {
      global: {
        plugins: [i18n],
        stubs: {
          StatusGate: { setup: () => ({ data }), template: '<div><slot :data="data" /></div>' },
          RouterLink: true,
          TimeChart: true,
        },
      },
    })
  }

  function predictionsPage(goal: SuggestionGoal | null) {
    return predictionsView(goal).text()
  }

  function accuracyLine(races: number, tooSlow: number) {
    const page = predictionsView(null, { races, too_slow: tooSlow, mean_error: 0.042 })
    const line = page.findAll('p').find((p) => p.text().startsWith('Average error over your'))
    return line && { text: line.text(), folded: line.element.closest('details') !== null }
  }

  it('says what the race-day time counts, and nothing without one', () => {
    const page = predictionsPage(HALF)
    expect(page).toContain('Predicted time on the day: 1\u00a0h\u00a032')
    expect(page).toContain(NOTE)
    expect(predictionsPage({ ...HALF, kind: 'trail' })).not.toContain(NOTE)
    expect(predictionsPage(null)).not.toContain(NOTE)
  })

  it('shows how far its past predictions fell from three races or more', () => {
    expect(accuracyLine(3, 2)).toEqual({
      text: 'Average error over your 3 races: 4 %, usually too slow',
      folded: false,
    })
    expect(accuracyLine(3, 1)?.text).toBe('Average error over your 3 races: 4 %, usually too fast')
    expect(accuracyLine(4, 2)?.text).toBe('Average error over your 4 races: 4 %, usually too slow')
    expect(accuracyLine(2, 2)).toBeUndefined()
  })

  it('gives the marathon time of the curve and what the training adds, only when it adds some', () => {
    const page = predictionsView(null, undefined, { cost: 0.034, parts: { own: 11_400 } })
    const line = page.findAll('p').find((p) => p.text().startsWith('Marathon'))
    expect(line?.text()).toBe('Marathon: 3:10:00 with full preparation, +3\u00a0% as you train now')
    expect(line?.element.closest('details')).toBeNull()
    expect(predictionsView(null).text()).not.toContain('Marathon:')
  })

  it('folds nothing away', () => {
    expect(predictionsView(null).findAllComponents({ name: 'MoreInfo' })).toHaveLength(0)
  })
})

const BALANCE: Balance = {
  days: 28,
  total: 1000,
  other_share: 0.12,
  sessions: { low: 9, high: 3, anaerobic: 1 },
  parts: {
    low: { value: 800, share: 0.8, share_low: 0.75, share_high: 0.85 },
    high: { value: 200, share: 0.2, share_low: 0.15, share_high: 0.25 },
    fast: { minutes: 6, usual_minutes: 8, plain_minutes: 9, usual_weeks: 13 },
  },
  easy_hr: 142.4,
  easy_hr_entered: false,
  easy_hr_given: null,
  easy_hr_margin: 5,
  fast_min_seconds: 10,
  critical_pace: 250,
  fast_full_pace: 225,
  verdict: null,
}

describe('the balance card', () => {
  function gauges(balance: Balance) {
    return mount(BalanceGauges, { props: { balance }, global: { plugins: [i18n] } })
  }

  it('shows its figures in plain lines, with nothing folded', () => {
    const card = gauges(BALANCE)
    const lines = card.findAll('p').map((p) => p.text())
    expect(lines).toContain('Runs: 9 easy · 3 sustained · 1 fast.')
    expect(lines).toContain('30-minute pace: 4:10 /km')
    expect(lines).toContain('Other activities: 12\u00a0% of the load')
    expect(lines).toContain('Not set: 142 bpm by default, hence the range.')
    expect(card.find('details').exists()).toBe(false)
  })

  it('leaves out the lines with nothing to say', () => {
    const text = gauges({ ...BALANCE, other_share: 0, critical_pace: null }).text()
    expect(text).not.toContain('Other activities')
    expect(text).not.toContain('30-minute pace')
  })

  it("says when the threshold is the athlete's own", () => {
    expect(gauges({ ...BALANCE, easy_hr_entered: true }).text()).toContain(
      'Entered by you: 142 bpm.',
    )
  })
})

describe('the load page', () => {
  function loadPage(estimated: number) {
    const window = { weeks: 4, seconds: [3600, 600, 300], share: [0.8, 0.13, 0.07], sessions: {} }
    const data = {
      status: { long_change: 0.02 },
      load: {
        days: [],
        previous_weeks: [],
        previous_mean: 0,
        week: 300,
        weekly_km: 40,
        estimated_share_28d: estimated,
        long_run_spikes: [
          { activity_id: 'a', day: '2026-11-29', distance: 24_000, previous_longest: 20_000 },
        ],
        spike_rule: { ratio: 0.1, days: 30 },
      },
      balance: BALANCE,
      intensity: {
        thresholds: { lt1_hr: 141.6, lt2_hr: 168.2, lt2_personal: true },
        four_weeks: window,
        twelve_weeks: { ...window, weeks: 12 },
      },
      activities: [],
    }
    return mount(TrainingStatusLoadView, {
      global: {
        plugins: [i18n],
        stubs: {
          StatusGate: { setup: () => ({ data }), template: '<div><slot :data="data" /></div>' },
          RouterLink: true,
          TimeChart: true,
        },
      },
    })
  }

  it('states a jump in distance as the fact measured', () => {
    expect(loadPage(0).text()).toMatch(
      /Run on .*: 24\.0 km, \+20\u00a0% against your longest run of the previous 30 days\.(?! Such)/,
    )
  })

  it('shows the zones and their limits in the balance card, unfolded', () => {
    const page = loadPage(0)
    expect(page.find('details').exists()).toBe(false)
    const lines = page.findAll('p').map((p) => p.text())
    expect(lines).toContain(
      'Easy up to 142 bpm, hard above 168 bpm. Upper limit estimated from your races.',
    )
    expect(page.text()).toContain('Time per heart rate zone, last 12 weeks')
  })

  it('tells the share of estimated load only when there is some', () => {
    const line = 'Load estimated from pace, last 4 weeks: 7\u00a0%'
    expect(
      loadPage(0.07)
        .findAll('p')
        .map((p) => p.text()),
    ).toContain(line)
    expect(loadPage(0).text()).not.toContain('estimated from pace')
  })
})

// Keys that must stay out of every catalogue; i18nKeys.spec fails on any call left behind.
const FOLDED_AWAY = [
  'load.chartHint',
  'balance.explainDefault',
  'balance.explainEntered',
  'balance.explainFast',
  'balance.disclaimer',
  'balance.range',
  'predictions.keyHint',
  'predictions.historyHint',
  'predictions.racesHint',
  'predictions.racesMore',
  'predictions.basis',
  'predictions.gammaPersonal',
  'predictions.gammaDefault',
  'predictions.marathonReady',
  'fitness.thresholdsChartHint',
  'fitness.trendIntro',
  'fitness.chartHint',
  'fitness.anchors',
  'fitness.restMeasured',
  'fitness.restDefault',
  'recovery.noAdvice',
  'recovery.hrvHint',
  'fatigue.how',
  'fatigue.hint',
  'data.recentHint',
  'activity.boutsHint',
  'activity.boutsMore',
  'activity.title',
]

describe('the training status screens carry no how-it-works text', () => {
  const LOCALES = join(process.cwd(), 'src/i18n/locales')

  it('has no method note left to mount', () => {
    expect(
      existsSync(join(process.cwd(), 'src/features/trainingStatus/components/MethodNote.vue')),
    ).toBe(false)
  })

  it.each(readdirSync(LOCALES))('keeps no method sentences in the %s catalogue', (locale) => {
    const catalogue = JSON.parse(readFileSync(join(LOCALES, locale, 'trainingStatus.json'), 'utf8'))
    expect(catalogue).not.toHaveProperty('method')
    for (const key of FOLDED_AWAY) expect(catalogue).not.toHaveProperty(key)
  })

  it.each(['Load', 'Fitness', 'Predictions', 'Recovery', 'Activity'])(
    'folds nothing away on the %s page',
    (view) => {
      const source = readFileSync(
        join(process.cwd(), `src/features/trainingStatus/views/TrainingStatus${view}View.vue`),
        'utf8',
      )
      expect(source).not.toContain('<MoreInfo')
    },
  )

  it('needs every fold-out to say what it holds', () => {
    const english = JSON.parse(readFileSync(join(LOCALES, 'en', 'trainingStatus.json'), 'utf8'))
    expect(english).not.toHaveProperty('more')
  })
})
