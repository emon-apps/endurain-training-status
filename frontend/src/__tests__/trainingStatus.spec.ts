import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

import {
  type DOMWrapper,
  flushPromises,
  mount,
  RouterLinkStub,
  type VueWrapper,
} from '@vue/test-utils'
import { defineComponent, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import verdictsSource from '@/features/trainingStatus/utils/verdicts.ts?raw'
import whySource from '@/features/trainingStatus/utils/why.ts?raw'

import type {
  ActivitySummary,
  Balance,
  DataFlag,
  StatusLabel,
  SuggestedDay,
  SuggestedSession,
  Suggestion,
  SuggestionGoal,
  SuggestionWeek,
  TrainingStatus,
} from '@/features/trainingStatus/types'

import i18n, { loadLocaleMessages } from '@/i18n'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import EasyThresholdCard from '@/features/trainingStatus/components/EasyThresholdCard.vue'
import TimeChart from '@/features/trainingStatus/components/TimeChart.vue'
import TodayCard from '@/features/trainingStatus/components/TodayCard.vue'
import StatTile from '@/features/trainingStatus/components/StatTile.vue'
import TrainingStatusDataView from '@/features/trainingStatus/views/TrainingStatusDataView.vue'
import TrainingStatusLoadView from '@/features/trainingStatus/views/TrainingStatusLoadView.vue'
import TrainingStatusOverviewView from '@/features/trainingStatus/views/TrainingStatusOverviewView.vue'
import TrainingStatusPredictionsView from '@/features/trainingStatus/views/TrainingStatusPredictionsView.vue'
import TrainingStatusSessionView from '@/features/trainingStatus/views/TrainingStatusSessionView.vue'

import { easyThresholdNote } from '@/features/trainingStatus/utils/easyThreshold'
import { flagLabels } from '@/features/trainingStatus/utils/flags'
import { MAX_HEART_RATE_ANCHOR } from '@/features/trainingStatus/utils/maxHeartRate'
import {
  formatMinutes,
  formatNumber,
  formatPaceKm,
  formatPercent,
  formatPredicted,
  formatSeconds,
  formatSigned,
  withUnit,
} from '@/features/trainingStatus/utils/format'

import {
  carriesEndurance,
  dayTone,
  easyMark,
  isDayRun,
  ranTodayLink,
  sessionPhases,
  sessionProfile,
  weekDays,
  weekFromSuggestion,
  weekTotals,
} from '@/features/trainingStatus/utils/suggestion'
import {
  canSendToWatch,
  goalTimes,
  isRunDay,
  opensRaceDay,
  serverGoalErrors,
} from '@/features/trainingStatus/utils/goal'
import { HttpError } from '@/services/http'

let sessionStatus: unknown

vi.mock('@/features/auth/composables/useCurrentUser', () => ({
  useCurrentUser: () => ({ data: ref({ isGarminConnectLinked: true }) }),
}))
vi.mock('@/features/trainingStatus/composables/useTrainingStatus', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  useTrainingStatusQuery: () => ({ data: ref(sessionStatus) }),
  useRaceFlagMutation: () => ({ isPending: ref(false), mutate: () => {} }),
  useEffortFlagMutation: () => ({ isPending: ref(false), mutate: () => {} }),
  useRunSearchQuery: () => ({ data: ref([]) }),
  useStartPauseMutation: () => ({ isPending: ref(false), isError: ref(false), mutate: () => {} }),
  useEndPauseMutation: () => ({ isPending: ref(false), isError: ref(false), mutate: () => {} }),
  useSettingsQuery: () => ({ data: ref({ easy_hr: null, version: 1 }) }),
  useSettingsMutation: () => ({
    isPending: ref(false),
    isError: ref(false),
    error: ref(null),
    mutate: () => {},
  }),
}))
import { statusTone } from '@/features/trainingStatus/utils/verdicts'
import { type StatusWhy, statusWhy } from '@/features/trainingStatus/utils/why'

// The screens lay out their cards in the order a Pinia store keeps.
beforeEach(() => {
  setActivePinia(createPinia())
})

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

// The server names a run by its UUID.
const RUN_ID = '0b7e6c1a-0000-4000-8000-000000000042'

describe('training status display helpers', () => {
  it('keeps the everyday colour of a status until the engine raises the tone', () => {
    expect(statusTone(status({}))).toBe('good')
    expect(statusTone(status({ code: 'maintaining' }))).toBe('neutral')
    expect(statusTone(status({ tone: 'watch', caution: true }))).toBe('warn')
    expect(statusTone(status({ code: 'possible_illness', tone: 'alert' }))).toBe('alert')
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

  it('writes a signed share to the decimals asked, whole by default', () => {
    expect(formatSigned(0.015, 1)).toBe('+1.5\u00a0%')
    expect(formatSigned(0.0075, 1)).toBe('+0.8\u00a0%')
    expect(formatSigned(0.015)).toBe('+2\u00a0%')
    expect(formatSigned(-0.034)).toBe('-3\u00a0%')
    expect(formatSigned(-0.004)).toBe('0\u00a0%')
    expect(formatSigned(59)).toBe('+5900\u00a0%')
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
    expect(literals(verdictsSource)).toEqual([])
  })

  it('judges nothing by a figure in the figures behind the status', () => {
    // 1 only turns a ratio into a change, gives one decimal, or stands for a top of zero
    expect(literals(whySource)).toEqual(['1'])
  })

  it('keeps to drawing figures in the intensity card', () => {
    const source = readFileSync(
      join(process.cwd(), 'src/features/trainingStatus/components/IntensityCard.vue'),
      'utf8',
    )
    expect(literals(source.slice(0, source.indexOf('</script>')))).toEqual([])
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

const STEADY: SuggestedSession = {
  type: 'steady',
  main: false,
  reps: 2,
  rep_seconds: 600,
  recovery_seconds: 180,
  pace_slow: 290,
  pace_fast: 280,
  warmup_seconds: 1800,
  cooldown_seconds: 1620,
  seconds: 4800,
}

const SURGES: SuggestedSession = {
  type: 'surges',
  main: false,
  reps: 6,
  rep_seconds: 30,
  recovery_seconds: 270,
  pace_slow: 214,
  pace_fast: 205,
  warmup_seconds: 1500,
  cooldown_seconds: 1350,
  seconds: 4380,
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
    const { bars, ticks } = sessionProfile(VO2MAX, [331])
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
    const { bars, ticks } = sessionProfile(hills, [331])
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
    expect(weekTotals(weekFromSuggestion(suggestion))).toEqual({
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
  target_seconds: null,
  specific_weeks: 8,
  specific_weeks_left: 0,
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
    const week = { day: '2026-12-16', week: { start: '2026-12-14', done_days: [] } }
    expect(canSendToWatch(planned('2026-12-20', { kind: 'race' }), week)).toBe(false)
    expect(canSendToWatch(planned('2026-12-20', { kind: 'rest' }), week)).toBe(false)
    expect(canSendToWatch(planned('2026-12-20', { kind: 'long' }), week)).toBe(true)
    expect(canSendToWatch(planned('2026-12-20', { kind: 'long', is_done: true }), week)).toBe(false)
  })

  it('sends a run of any day from today to Sunday, and none before or after', () => {
    const week = { day: '2026-12-16', week: { start: '2026-12-14', done_days: [] } }
    const run = (day: string) => canSendToWatch(planned(day, { kind: 'easy' }), week)
    expect(['2026-12-15', '2026-12-16', '2026-12-17', '2026-12-20', '2026-12-21'].map(run)).toEqual(
      [false, true, true, true, false],
    )
  })

  it('counts easy, quality and long days as runs, done or not, and nothing else', () => {
    for (const kind of ['easy', 'quality', 'long'] as const) {
      expect(isRunDay(planned('2026-12-20', { kind }))).toBe(true)
      expect(isRunDay(planned('2026-12-20', { kind, is_done: true }))).toBe(true)
    }
    for (const kind of ['rest', 'pause', 'race'] as const)
      expect(isRunDay(planned('2026-12-20', { kind }))).toBe(false)
  })

  it('opens its page on a road race not yet run, and on nothing else', () => {
    const road = { ...HALF, pace: 262 }
    const race = planned('2026-12-20', { kind: 'race' })
    expect(opensRaceDay(race, road)).toBe(true)
    expect(opensRaceDay(race, { ...road, kind: 'trail', pace: null })).toBe(false)
    expect(opensRaceDay({ ...race, is_done: true }, road)).toBe(false)
    expect(opensRaceDay(race, HALF)).toBe(false)
    expect(opensRaceDay(race, null)).toBe(false)
    expect(opensRaceDay(planned('2026-12-20', { kind: 'long' }), road)).toBe(false)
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

  it('rounds the time of a race at another distance by its length, as the four names are', () => {
    function road(metres: number, seconds: number): string | undefined {
      const times = { expected_seconds: seconds, low_seconds: seconds, high_seconds: seconds }
      return goalTimes({ ...HALF, ...times, kind: 'road', distance_m: metres })?.time
    }
    expect(road(15000, 3389)).toBe('56:30')
    expect(road(15000, 3387)).toBe('56:25')
    expect(road(30000, 7200)).toBe('2\u00a0h\u00a000')
    expect(road(30000, 7229)).toBe('2\u00a0h\u00a000')
    expect(road(21000, 5403)).toBe('1:30:05')
    expect(road(22000, 5403)).toBe('1\u00a0h\u00a030')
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

  const FIFTEEN: SuggestionGoal = { ...HALF, kind: 'road', distance_m: 15000 }
  const FIFTEEN_KM = withUnit(formatNumber(15), 'km')

  it('names a race at another distance by its kilometres, and by "Other distance" without them', () => {
    const text = suggestionText()
    expect(text.goalLine({ ...FIFTEEN, phase: 'specific', days_left: 45 })).toBe(
      `${FIFTEEN_KM} on Dec 20 · 45 days to go · specific preparation`,
    )
    expect(text.goalLine({ ...FIFTEEN, distance_m: 12500 })).toMatch(
      new RegExp(`^${withUnit(formatNumber(12.5, 1), 'km')} on Dec 20 · `),
    )
    const older: Partial<SuggestionGoal> = { ...FIFTEEN }
    delete older.distance_m
    expect(text.goalLine(older as SuggestionGoal)).toMatch(/^Other distance on Dec 20 · /)
  })

  it('names the day of a race at another distance by its kilometres alone', () => {
    const text = suggestionText()
    const day = planned('2026-12-20', {
      kind: 'race',
      distance_km: 15,
      reasons: [{ code: 'race', kind: 'road' }],
    })
    expect(text.figures(day)).toBe(FIFTEEN_KM)
  })

  it('titles a race pace session without naming a distance, with its pace range', async () => {
    const session: SuggestedSession = {
      ...VO2MAX,
      type: 'pace_race',
      reps: 3,
      rep_seconds: 480,
      pace_slow: 230,
      pace_fast: 225,
    }
    const text = suggestionText()
    expect(text.sessionTitle(session)).toBe(`Race pace: 3 × ${formatMinutes(8)}`)
    expect(text.pace(session)).toBe(
      i18n.global.t('trainingStatus.session.between', {
        slow: formatPaceKm(230),
        fast: formatPaceKm(225),
      }),
    )
    await loadLocaleMessages('fr')
    i18n.global.locale.value = 'fr'
    try {
      expect(text.sessionTitle(session)).toBe(`Allure de course : 3 × ${formatMinutes(8)}`)
    } finally {
      i18n.global.locale.value = 'en'
    }
  })

  it('gives the predicted time with its range while automatic, and the planned time to the second once typed', () => {
    const text = suggestionText()
    const predicted =
      'Predicted time on the day: 1\u00a0h\u00a032 (between 1\u00a0h\u00a029 and 1\u00a0h\u00a036)'
    expect(text.predicted(HALF)).toBe(predicted)
    expect(text.predicted({ ...HALF, target_seconds: 5071 })).toBe('Planned time: 1:24:31')
    const older: Partial<SuggestionGoal> = { ...HALF }
    delete older.target_seconds
    expect(text.predicted(older as SuggestionGoal)).toBe(predicted)
  })
})

describe('a long run with blocks', () => {
  const long = (fields: Partial<SuggestedDay>) =>
    planned('2026-12-06', { kind: 'long', minutes: 80, distance_km: 16, km: 16, ...fields })

  it('is titled after its blocks, and plainly without them', () => {
    const text = suggestionText()
    expect(text.title(long({ session: STEADY }))).toBe(
      `Long run: 2 × ${formatMinutes(10)} at marathon pace`,
    )
    expect(text.title(long({ session: SURGES }))).toBe(`Long run: 6 surges of ${formatSeconds(30)}`)
    expect(text.title(long({ session: null }))).toBe('Long run')
  })

  it('gives the pace band of its blocks', () => {
    const text = suggestionText()
    expect(text.pace(STEADY)).toBe(`Between ${formatPaceKm(290)} and ${formatPaceKm(280)}`)
    expect(text.pace(SURGES)).toBe(`Between ${formatPaceKm(214)} and ${formatPaceKm(205)}`)
  })

  it('keeps its phases summing to its length, 30 s surges included', () => {
    for (const s of [STEADY, SURGES])
      expect(sessionPhases(s).reduce((sum, p) => sum + p.seconds, 0)).toBe(s.seconds)
  })

  function card(
    day: SuggestedDay,
    doneToday: Suggestion['done_today'] = null,
    goal: SuggestionGoal | null = null,
  ) {
    const suggestion = {
      goal,
      day: day.day,
      signals: [],
      held: [],
      week: { start: '2026-11-30', done_days: [] },
      days: [day],
      done_today: doneToday,
      paces: { threshold: 250, vo2max_slow: 214, vo2max_fast: 205, easy: 330 },
      moves: [],
      strength: { sessions: [] },
    } as Suggestion
    return mount(TodayCard, {
      props: { suggestion },
      global: {
        plugins: [i18n],
        stubs: { RouterLink: { props: ['to'], template: '<a :data-to="to?.name"><slot /></a>' } },
      },
    })
  }

  it('opens its session from the card, with its blocks and their pace', () => {
    const text = card(long({ session: STEADY, reasons: [{ code: 'long_steady' }] })).text()
    expect(text).toContain(`Long run: 2 × ${formatMinutes(10)} at marathon pace`)
    expect(text).toContain(`Between ${formatPaceKm(290)} and ${formatPaceKm(280)}`)
    expect(text).toContain('See the session')
    expect(text).not.toContain('Why?')
  })

  it('keeps its reasons folded on the card when it is all easy', () => {
    const text = card(long({ session: null, reasons: [{ code: 'long_easy_light' }] })).text()
    expect(text).toContain('Long run')
    expect(text).toContain('Why?')
    expect(text).toContain('Lighter week: the long run stays all easy.')
    expect(text).toContain('See the session')
  })

  it('opens the session of an easy run from the card, its reasons still folded', () => {
    const text = card(planned('2026-12-03', { reasons: [{ code: 'after_session' }] })).text()
    expect(text).toContain('Easy run')
    expect(text).toContain('See the session')
    expect(text).toContain('Why?')
    expect(text).toContain('The day after a session.')
  })

  it('keeps the session of an easy run on the card once it is done', () => {
    const ran = { load: 70, minutes: 60, km: 11, hard: false }
    const text = card(planned('2026-12-03', { is_done: true }), ran).text()
    expect(text).toContain(`Done today: ${formatMinutes(60)}`)
    expect(text).toContain('See the session')
  })

  it('leads from the done line to its run, outside the session link, only when it names one', () => {
    const today = planned('2026-12-03', { is_done: true })
    const ran = { load: 70, minutes: 60, km: 11, hard: false }
    const done = `Done today: ${formatMinutes(60)}`
    const holding = (page: VueWrapper) => page.findAll('a').filter((a) => a.text().includes(done))

    const named = card(today, { ...ran, activity_id: RUN_ID })
    expect(holding(named)).toHaveLength(1)
    expect(holding(named)[0]!.text()).not.toContain('See the session')
    expect(named.findAll('a a')).toHaveLength(0)

    const unnamed = holding(card(today, ran))
    expect(unnamed).toHaveLength(1)
    expect(unnamed[0]!.text()).toContain('See the session')
  })

  describe('on the race day', () => {
    const ROAD = { ...HALF, days_left: 0, pace: 262 }
    const TRAIL = { ...ROAD, kind: 'trail' as const, pace: null, passages: [] }
    const raceDay = (fields: Partial<SuggestedDay> = {}) =>
      planned('2026-12-20', {
        kind: 'race',
        distance_km: 21.0975,
        reasons: [{ code: 'race', kind: 'half' }],
        ...fields,
      })
    const opening = (page: VueWrapper) =>
      page.findAll('a').filter((a) => a.text().includes('See the session'))

    it('opens the race page from the card of a road race, without its fold', () => {
      const page = card(raceDay(), null, ROAD)
      expect(opening(page)).toHaveLength(1)
      expect(opening(page)[0]!.attributes('data-to')).toBe('training-status-session')
      expect(page.text()).not.toContain('Why?')
    })

    it('leaves the card of a trail closed, its fold kept', () => {
      const page = card(raceDay(), null, TRAIL)
      expect(page.text()).not.toContain('See the session')
      expect(page.text()).toContain('Why?')
    })

    it('names a race at another distance by its kilometres among the reasons of the day once run', () => {
      const fifteen = { ...ROAD, kind: 'road' as const, distance_m: 15000 }
      const day = raceDay({
        is_done: true,
        distance_km: 15,
        reasons: [{ code: 'race', kind: 'road' }],
      })
      expect(card(day, null, fifteen).text()).toContain(
        `Your race: ${withUnit(formatNumber(15), 'km')}.`,
      )
    })

    it('still opens the race after a warm-up, which does not run it', () => {
      const warmUp = { load: 10, minutes: 12, km: 2, hard: false, activity_id: RUN_ID }
      const page = card(raceDay(), warmUp, ROAD)
      expect(opening(page)).toHaveLength(1)
      expect(page.text()).not.toContain(`Done today: ${formatMinutes(12)}`)
    })
  })

  it('offers no session on a rest day', () => {
    const rest = planned('2026-12-03', { kind: 'rest', reasons: [{ code: 'after_long' }] })
    const text = card(rest).text()
    expect(text).not.toContain('See the session')
    expect(text).toContain('Why?')
  })
})

describe("the link of today's run", () => {
  const ran = { load: 70, minutes: 60, km: 11, hard: false, activity_id: RUN_ID }
  function today(fields: Partial<Suggestion>) {
    const days = [planned('2026-12-03', { is_done: true })]
    return { day: '2026-12-03', days, ...fields } as Suggestion
  }

  it('names the run of a day done, and nothing without a run or before the day is done', () => {
    expect(ranTodayLink(today({ done_today: ran }))).toEqual({
      name: 'training-status-activity',
      params: { id: RUN_ID },
    })
    expect(ranTodayLink(today({ done_today: { ...ran, activity_id: null } }))).toBeNull()
    expect(ranTodayLink(today({ done_today: null }))).toBeNull()
    const notDone = today({ done_today: ran, days: [planned('2026-12-03')] })
    expect(ranTodayLink(notDone)).toBeNull()
  })
})

/** The week a page's day falls in, which bounds what it can send to the watch. */
function weekOf(day: string) {
  const monday = new Date(`${day}T00:00:00Z`)
  monday.setUTCDate(monday.getUTCDate() - ((monday.getUTCDay() + 6) % 7))
  return { start: monday.toISOString().slice(0, 10), done_days: [] }
}

describe('the session page', () => {
  function sessionPage(day: SuggestedDay, goal?: SuggestionGoal) {
    const week = weekOf(day.day)
    const data = {
      suggestion: { day: day.day, week, days: [day], done_today: null, paces: { easy: 330 }, goal },
    }
    sessionStatus = data
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/', component: { render: () => null } }],
    })
    return mount(TrainingStatusSessionView, {
      global: {
        plugins: [i18n, router],
        stubs: {
          StatusGate: { setup: () => ({ data }), template: '<div><slot :data="data" /></div>' },
          RouterLink: true,
          SendToWatch: true,
        },
      },
    })
  }

  const steps = (page: ReturnType<typeof sessionPage>) => page.findAll('ol > li')
  const stepTitles = (page: ReturnType<typeof sessionPage>) =>
    steps(page).map((li) => li.find('.text-item-title').text())
  const BY_FEEL = 'Run the blocks by feel: slower than the range is fine.'
  const between = (duration: string) => i18n.global.t('trainingStatus.today.recovery', { duration })

  it('runs a long run easy, then its blocks, then easy to its distance', () => {
    const day = planned('2026-12-06', {
      kind: 'long',
      minutes: 80,
      distance_km: 16,
      session: STEADY,
    })
    const page = sessionPage(day)
    expect(stepTitles(page)).toEqual([
      'Easy',
      `2 × ${formatMinutes(10)}`,
      between(formatMinutes(3)),
      `Easy up to ${withUnit(formatNumber(16), 'km')}`,
    ])
    expect(steps(page)[0]!.text()).toContain(formatMinutes(30))
    expect(steps(page)[1]!.text()).toContain(
      `Between ${formatPaceKm(290)} and ${formatPaceKm(280)}`,
    )
    expect(page.text()).toContain(BY_FEEL)
    expect(page.text()).not.toContain('Warm-up')
    expect(page.text()).not.toContain('Cool-down')
  })

  it('lists the steps in one card, in the order run, with no total for the work', () => {
    const page = sessionPage(planned('2026-12-03', { kind: 'quality', session: VO2MAX }))
    const list = page.findAll('ol')
    expect(list).toHaveLength(1)
    expect(list[0]!.attributes('data-slot')).toBe('card')
    expect(stepTitles(page)).toEqual([
      'Warm-up',
      `6 × ${formatSeconds(90)}`,
      between(formatSeconds(90)),
      'Cool-down',
    ])
    const work = steps(page)[1]!
    expect(work.text()).toContain(`Between ${formatPaceKm(214)} and ${formatPaceKm(205)}`)
    // 6 × 90 s with 5 recoveries of 90 s between them
    expect(list[0]!.text()).not.toContain(formatSeconds(990))
    expect(steps(page)[2]!.find('.border-dashed').exists()).toBe(true)
    expect(page.text()).not.toContain('Dashed: jog or climb, no set pace.')
  })

  it('runs a hill session back down between its climbs, for the time it lasts', () => {
    const hills = { ...VO2MAX, type: 'hills' as const, pace_slow: null, pace_fast: null }
    const page = sessionPage(planned('2026-12-03', { kind: 'quality', session: hills }))
    expect(stepTitles(page)[2]).toBe(i18n.global.t('trainingStatus.today.recoveryDown'))
    expect(steps(page)[2]!.text()).toContain(formatSeconds(90))
    expect(steps(page)[1]!.text()).toContain(i18n.global.t('trainingStatus.session.uphill'))
  })

  it('says no effort uphill for work with no pace that is no climb, nor a recovery that does not happen', () => {
    const unpaced = { ...VO2MAX, type: 'threshold' as const, pace_slow: null, pace_fast: null }
    const page = sessionPage(planned('2026-12-03', { kind: 'quality', session: unpaced }))
    expect(page.find('ol').text()).not.toContain(i18n.global.t('trainingStatus.session.uphill'))
    const once = { ...VO2MAX, reps: 1 }
    const onceDay = planned('2026-12-03', { kind: 'quality', session: once })
    expect(stepTitles(sessionPage(onceDay))).toEqual([
      'Warm-up',
      `1 × ${formatSeconds(90)}`,
      'Cool-down',
    ])
    const oneHill = { ...VO2MAX, type: 'hills' as const, reps: 1, pace_slow: null, pace_fast: null }
    const oneHillDay = planned('2026-12-03', { kind: 'quality', session: oneHill })
    expect(stepTitles(sessionPage(oneHillDay))).toEqual([
      'Warm-up',
      `1 × ${formatSeconds(90)}`,
      'Cool-down',
    ])
    const unbroken = { ...VO2MAX, recovery_seconds: 0 }
    const unbrokenDay = planned('2026-12-03', { kind: 'quality', session: unbroken })
    expect(stepTitles(sessionPage(unbrokenDay))).toEqual([
      'Warm-up',
      `6 × ${formatSeconds(90)}`,
      'Cool-down',
    ])
  })

  it('heads its outline and its reasons as titles of their cards', () => {
    const day = planned('2026-12-03', {
      kind: 'quality',
      session: VO2MAX,
      reasons: [{ code: 'after_long' }],
    })
    const headings = sessionPage(day)
      .findAll('h3')
      .map((h) => h.text())
    expect(headings).toContain(i18n.global.t('trainingStatus.session.profileTitle'))
    expect(headings).toContain(i18n.global.t('trainingStatus.session.why'))
  })

  /** What the header says under the day, in order. */
  const underTitle = (page: ReturnType<typeof sessionPage>) =>
    page
      .find('header')
      .findAll(':scope > *')
      .slice(2)
      .map((line) => line.text())
  const whyCard = (page: ReturnType<typeof sessionPage>) =>
    page
      .findAll('h3')
      .find((h) => h.text() === i18n.global.t('trainingStatus.session.why'))!
      .element.closest('div')!
  const PROVISIONAL = i18n.global.t('trainingStatus.today.provisional')

  it('heads a VO2max session with its pace, then the provisional pace note out of its reasons', () => {
    const page = sessionPage(
      planned('2026-12-03', {
        kind: 'quality',
        session: VO2MAX,
        reasons: [{ code: 'after_long' }],
      }),
    )
    expect(underTitle(page)).toEqual([
      `Between ${formatPaceKm(214)} and ${formatPaceKm(205)}`,
      PROVISIONAL,
    ])
    expect(whyCard(page).textContent).not.toContain(PROVISIONAL)
  })

  it('heads a hill session with its effort, and another paced session without the note', () => {
    const hills = { ...VO2MAX, type: 'hills' as const, pace_slow: null, pace_fast: null }
    const hillDay = planned('2026-12-03', { kind: 'quality', session: hills })
    expect(underTitle(sessionPage(hillDay))).toEqual([
      i18n.global.t('trainingStatus.session.uphill'),
    ])
    const longDay = planned('2026-12-06', { kind: 'long', session: STEADY })
    expect(underTitle(sessionPage(longDay))).toEqual([
      `Between ${formatPaceKm(290)} and ${formatPaceKm(280)}`,
    ])
  })

  it('heads a day without a session, or a session neither paced nor uphill, with its day and name alone', () => {
    expect(underTitle(sessionPage(planned('2026-12-04')))).toEqual([])
    const unpaced = { ...VO2MAX, type: 'threshold' as const, pace_slow: null, pace_fast: null }
    const unpacedDay = planned('2026-12-03', { kind: 'quality', session: unpaced })
    expect(underTitle(sessionPage(unpacedDay))).toEqual([])
  })

  it('keeps the warm-up and cool-down of a quality session', () => {
    const page = sessionPage(planned('2026-12-03', { kind: 'quality', session: VO2MAX }))
    expect(stepTitles(page)[0]).toBe('Warm-up')
    const titles = stepTitles(page)
    expect(titles[titles.length - 1]).toBe('Cool-down')
    expect(page.text()).not.toContain(BY_FEEL)
  })

  it('offers no sending to the watch on the race day', () => {
    const race = planned('2026-12-20', { kind: 'race', distance_km: 21.0975 })
    expect(sessionPage(race).find('send-to-watch-stub').exists()).toBe(false)
    expect(
      sessionPage(planned('2026-12-20', { kind: 'long' }))
        .find('send-to-watch-stub')
        .exists(),
    ).toBe(true)
  })

  const RACE_DAY = planned('2026-12-20', { kind: 'race', distance_km: 21.0975, reasons: [] })
  const HALF_SPLITS: SuggestionGoal = {
    ...HALF,
    days_left: 0,
    phase: 'race',
    pace: 251,
    passages: [
      { km: 5, seconds: 1255 },
      { km: 10, seconds: 2510 },
      { km: 15, seconds: 3765 },
      { km: 20, seconds: 5020 },
    ],
  }
  const paceTile = (page: ReturnType<typeof sessionPage>) =>
    page
      .findAllComponents(StatTile)
      .find((tile) => tile.props('label') === i18n.global.t('trainingStatus.session.racePace'))
  const splits = (page: ReturnType<typeof sessionPage>) =>
    page.findAll('[data-test="passage"]').map((li) => li.findAll('span').map((span) => span.text()))
  const SESSION_TILES = ['duration', 'distance', 'load'].map((key) =>
    i18n.global.t(`trainingStatus.session.${key}`),
  )

  it('gives on the race day the race time, its even pace and the time at each mark', () => {
    const page = sessionPage(RACE_DAY, HALF_SPLITS)
    expect(page.text()).toContain(
      i18n.global.t('trainingStatus.raceGoal.predicted', {
        time: '1\u00a0h\u00a032',
        low: '1\u00a0h\u00a029',
        high: '1\u00a0h\u00a036',
      }),
    )
    expect(paceTile(page)?.props('value')).toBe('4:11\u00a0/km')
    expect(page.text()).toContain(i18n.global.t('trainingStatus.session.passages'))
    expect(splits(page)).toEqual([
      ['5\u00a0km', '20:55'],
      ['10\u00a0km', '41:50'],
      ['15\u00a0km', '1:02:45'],
      ['20\u00a0km', '1:23:40'],
    ])
    expect(page.find('send-to-watch-stub').exists()).toBe(false)
    const labels = page.findAllComponents(StatTile).map((tile) => tile.props('label'))
    for (const label of SESSION_TILES) expect(labels).not.toContain(label)
  })

  it('names the half-way mark of a marathon by the half', () => {
    const marathon: SuggestionGoal = {
      ...HALF_SPLITS,
      kind: 'marathon',
      pace: 300,
      passages: [
        { km: 20, seconds: 6000 },
        { km: 21.0975, seconds: 6329 },
        { km: 25, seconds: 7500 },
      ],
    }
    const page = sessionPage({ ...RACE_DAY, distance_km: 42.195 }, marathon)
    expect(splits(page)).toEqual([
      ['20\u00a0km', '1:40:00'],
      [i18n.global.t('trainingStatus.racesShort.half'), '1:45:29'],
      ['25\u00a0km', '2:05:00'],
    ])
  })

  it('gives a race at another distance its pace, its marks and its name, and no half-way mark', () => {
    const fifteen: SuggestionGoal = {
      ...HALF_SPLITS,
      kind: 'road',
      distance_m: 15000,
      expected_seconds: 3389,
      low_seconds: 3300,
      high_seconds: 3480,
      pace: 226,
      passages: [
        { km: 5, seconds: 1130 },
        { km: 10, seconds: 2260 },
      ],
    }
    const page = sessionPage(
      { ...RACE_DAY, distance_km: 15, reasons: [{ code: 'race', kind: 'road' }] },
      fifteen,
    )
    expect(paceTile(page)?.props('value')).toBe('3:46\u00a0/km')
    expect(splits(page)).toEqual([
      ['5\u00a0km', '18:50'],
      ['10\u00a0km', '37:40'],
    ])
    expect(page.text()).not.toContain(i18n.global.t('trainingStatus.racesShort.half'))
    expect(page.text()).toContain(`Your race: ${withUnit(formatNumber(15), 'km')}.`)
    expect(page.text()).not.toContain('trainingStatus.')
  })

  it('gives the planned time and its pace once the runner typed one', () => {
    const page = sessionPage(RACE_DAY, {
      ...HALF_SPLITS,
      target_seconds: 5400,
      pace: 256,
      passages: [{ km: 5, seconds: 1280 }],
    })
    expect(page.text()).toContain(
      i18n.global.t('trainingStatus.raceGoal.targetLine', { time: '1:30:00' }),
    )
    expect(paceTile(page)?.props('value')).toBe('4:16\u00a0/km')
    expect(splits(page)).toEqual([['5\u00a0km', '21:20']])
  })

  it('gives neither pace nor marks for a trail, from a server without them, or once the race is run', () => {
    const trail: SuggestionGoal = {
      ...HALF,
      kind: 'trail',
      expected_seconds: null,
      low_seconds: null,
      high_seconds: null,
      pace: null,
      passages: [],
    }
    const pages = [
      sessionPage(RACE_DAY, trail),
      sessionPage(RACE_DAY, HALF),
      sessionPage({ ...RACE_DAY, is_done: true }, HALF_SPLITS),
    ]
    for (const page of pages) {
      expect(paceTile(page)).toBeUndefined()
      expect(page.text()).not.toContain(i18n.global.t('trainingStatus.session.passages'))
      expect(splits(page)).toEqual([])
      expect(page.text()).not.toContain('1\u00a0h\u00a032')
      expect(page.find('send-to-watch-stub').exists()).toBe(false)
      expect(page.find('h3').text()).toBe(i18n.global.t('trainingStatus.today.titles.race'))
    }
  })
})

function daysAgo(days: number): string {
  return new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10)
}

/** Text, accessible name and state of each tab of the period group, which names itself. */
function periodTabs(page: VueWrapper) {
  const group = page.get('[role="tablist"]')
  expect(group.attributes('aria-label')).toBe(i18n.global.t('trainingStatus.range.label'))
  return group.findAll('[role="tab"]').map((tab) => {
    const { 'aria-label': name, 'aria-selected': selected } = tab.attributes()
    return [tab.text(), name, selected]
  })
}

async function choosePeriod(page: VueWrapper, name: string) {
  await page.get(`[role="tab"][aria-label="${name}"]`).trigger('mousedown', { button: 0 })
  await flushPromises()
}

describe('the predictions page', () => {
  function predictionsView(
    goal: SuggestionGoal | null,
    accuracy = { races: 0, too_slow: 0, mean_error: null as number | null },
    marathon: {
      cost: number
      parts: Record<string, number>
      experience?: number
      marathons_run?: number
    } = { cost: 0, parts: {} },
    history: object[] = [],
    reference: object = {},
  ) {
    const race = { seconds: 1200, low: 1170, high: 1230, pace: 240 }
    const data = {
      suggestion: { goal },
      races: [],
      predictions: {
        races: { '5k': race, '10k': race, half: race, marathon: race },
        key_sessions: [],
        history,
        reference: null,
        reference_age_days: null,
        reference_fresh: false,
        ignored: [],
        gamma_personal: false,
        marathon,
        accuracy,
        ...reference,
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

  function accuracyLine(races: number, tooSlow: number) {
    const page = predictionsView(null, { races, too_slow: tooSlow, mean_error: 0.042 })
    const line = page.findAll('p').find((p) => p.text().startsWith('Average error over your'))
    return line && { text: line.text(), folded: line.element.closest('details') !== null }
  }

  /** The card of the race aimed at, told apart by its flag. */
  const goalCard = (page: ReturnType<typeof predictionsView>) =>
    page.findAll('[data-slot="card"]').find((card) => card.find('.text-goal').exists())

  it('sets the race-day time in figures as large as the tiles, its range below and no other text, and nothing more for a trail', () => {
    const page = predictionsView(HALF)
    const card = goalCard(page)!
    const lines = card.findAll(':scope > span')
    expect(lines[0]!.text()).toBe(suggestionText().goalLine(HALF))
    expect(lines.slice(1).map((line) => line.text())).toEqual([
      '1\u00a0h\u00a032',
      '1\u00a0h\u00a029 to 1\u00a0h\u00a036',
    ])
    const bare = (text: string) => text.replace(/\s+/g, '')
    expect(bare(card.text())).toBe(bare(lines.map((line) => line.text()).join('')))
    const tileTime = raceTiles(page)[0]!.findAll(':scope > span')[1]!
    expect(lines[1]!.classes()).toEqual(tileTime.classes())
    expect(page.text()).not.toContain('Predicted time on the day')

    const trail = goalCard(predictionsView({ ...HALF, kind: 'trail' }))!
    expect(trail.findAll(':scope > span')).toHaveLength(1)
  })

  it('sets the planned time in the large figures, to the second, with the prediction of the day below', () => {
    const page = predictionsView({ ...HALF, target_seconds: 5071 })
    const card = goalCard(page)!
    const lines = card.findAll(':scope > span')
    expect(lines.map((line) => line.text())).toEqual([
      suggestionText().goalLine(HALF),
      '1:24:31',
      "Your planned time. Today's prediction: 1\u00a0h\u00a032, between 1\u00a0h\u00a029 and 1\u00a0h\u00a036.",
    ])
    const bare = (text: string) => text.replace(/\s+/g, '')
    expect(bare(card.text())).toBe(bare(lines.map((line) => line.text()).join('')))
    const tileTime = raceTiles(page)[0]!.findAll(':scope > span')[1]!
    expect(lines[1]!.classes()).toEqual(tileTime.classes())
    expect(lines[2]!.classes()).toContain('text-hint')
    expect(raceTiles(page).map((tile) => tile.findAll(':scope > span')[1]!.text())).toEqual(
      raceTiles(predictionsView(HALF)).map((tile) => tile.findAll(':scope > span')[1]!.text()),
    )
  })

  /** The four race tiles, told apart by the pace they end on. */
  const raceTiles = (page: ReturnType<typeof predictionsView>) =>
    page.findAll('[data-slot="card"]').filter((card) => card.text().includes(formatPaceKm(240)))

  it('says the times come from the level entered while no time was measured, and only then', () => {
    const titles = (reference: object) =>
      predictionsView(null, undefined, undefined, [], reference)
        .findAll('.text-item-title')
        .map((title) => title.text())
    const NONE = i18n.global.t('trainingStatus.predictions.verdict.none')
    const DECLARED = i18n.global.t('trainingStatus.predictions.verdict.declared')

    expect(DECLARED).toBe('From the level you entered')
    expect(titles({ declared: true })).toContain(DECLARED)
    expect(titles({ declared: true })).not.toContain(NONE)
    expect(titles({ declared: false })).toContain(NONE)
    expect(titles({})).toContain(NONE)
    expect(
      predictionsView(null, undefined, undefined, [], {
        declared: true,
        reference_age_days: 12,
        reference_fresh: true,
      }).text(),
    ).toContain(i18n.global.t('trainingStatus.predictions.verdict.fresh'))
  })

  it('heads each race tile with a caption, its time the largest text of the tile', () => {
    const tiles = raceTiles(predictionsView(null))
    expect(tiles).toHaveLength(4)
    for (const tile of tiles) {
      const [label, time] = tile.findAll(':scope > span')
      expect(label!.classes()).toContain('text-caption')
      expect(label!.classes()).not.toContain('text-card-heading')
      expect(time!.classes()).toEqual(['text-metric', 'tabular-nums', 'sm:text-display'])
    }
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

  it('chooses the period of its history with tabs, beside the distance menu', async () => {
    const point = (day: string) => {
      const times = { '5k': 1200, '10k': 2500, half: 5500, marathon: 11_400 }
      return { day, low: times, high: times, ran: {}, ...times }
    }
    const page = predictionsView(null, undefined, undefined, [
      point(daysAgo(500)),
      point(daysAgo(100)),
    ])
    const title = i18n.global.t('trainingStatus.predictions.historyTitle')
    const chart = () => page.findAllComponents(TimeChart).find((c) => c.props('label') === title)!
    expect(page.findAll('select').map((s) => s.attributes('aria-label'))).toEqual([
      i18n.global.t('trainingStatus.predictions.distance'),
    ])
    expect(periodTabs(page)).toEqual([
      ['1 yr', '1 year', 'false'],
      ['2 yr', '2 years', 'true'],
      ['All', 'All time', 'false'],
    ])
    expect(chart().props('times')).toHaveLength(2)

    await choosePeriod(page, '1 year')

    expect(periodTabs(page)[0]).toEqual(['1 yr', '1 year', 'true'])
    expect(chart().props('times')).toHaveLength(1)
  })

  it('gives the marathon time of the curve and what the training adds, only when it adds some', () => {
    const page = predictionsView(null, undefined, { cost: 0.034, parts: { own: 11_400 } })
    const line = page.findAll('p').find((p) => p.text().startsWith('Marathon'))
    expect(line?.text()).toBe(
      `Marathon: ${formatPredicted(11_400, 'marathon')} with full preparation, +3\u00a0% as you train now`,
    )
    expect(line?.text()).not.toContain('3:10:00')
    expect(line?.element.closest('details')).toBeNull()
    expect(predictionsView(null).text()).not.toContain('Marathon:')
  })

  const lines = (page: ReturnType<typeof predictionsView>) => page.findAll('p').map((p) => p.text())
  const WELL_PREPARED = { cost: 0, parts: { own: 11_400 } }

  async function inFrench(read: () => string[]): Promise<string[]> {
    await loadLocaleMessages('fr')
    i18n.global.locale.value = 'fr'
    try {
      return read()
    } finally {
      i18n.global.locale.value = 'en'
    }
  }

  it('says what a first marathon adds, even with the whole preparation', async () => {
    const first = { ...WELL_PREPARED, experience: 0.015, marathons_run: 0 }
    expect(lines(predictionsView(null, undefined, first))).toContain('First marathon: +1.5\u00a0%')
    const french = await inFrench(() => lines(predictionsView(null, undefined, first)))
    expect(french).toContain('1er marathon : +1,5\u00a0%')
    expect(french.join(' ')).not.toContain('2e marathon')
    expect(french.join(' ')).not.toContain('préparation complète')
  })

  it('says what a second marathon adds', async () => {
    const second = { ...WELL_PREPARED, experience: 0.0075, marathons_run: 1 }
    const english = lines(predictionsView(null, undefined, second))
    expect(english).toContain('Second marathon: +0.8\u00a0%')
    expect(english.join(' ')).not.toContain('First marathon')
    const french = await inFrench(() => lines(predictionsView(null, undefined, second)))
    expect(french).toContain('2e marathon : +0,8\u00a0%')
    expect(french.join(' ')).not.toContain('1er marathon')
  })

  it('gives both lines when the preparation and a first marathon add their share', () => {
    const page = predictionsView(null, undefined, {
      cost: 0.034,
      parts: { own: 11_400 },
      experience: 0.015,
      marathons_run: 0,
    })
    const text = lines(page)
    expect(text).toContain(
      `Marathon: ${formatPredicted(11_400, 'marathon')} with full preparation, +3\u00a0% as you train now`,
    )
    expect(text).toContain('First marathon: +1.5\u00a0%')
  })

  it('gives no marathon card to a prepared runner who ran two', () => {
    const seasoned = { ...WELL_PREPARED, experience: 0, marathons_run: 2 }
    const text = predictionsView(null, undefined, seasoned).text()
    expect(text).not.toContain('marathon:')
    expect(text).not.toContain('Marathon:')
  })

  it('gives the half marathon time of the curve and what the training adds, only when it adds some', () => {
    const half = (cost: number) => ({ half: { cost, parts: { own: 5400 } } })
    const page = predictionsView(null, undefined, undefined, [], half(0.012))
    expect(lines(page)).toContain(
      `Half marathon: ${formatPredicted(5400, 'half')} with full preparation, +1\u00a0% as you train now`,
    )
    const barely = predictionsView(null, undefined, undefined, [], half(0.006))
    expect(barely.text()).toContain('Half marathon:')
    const ready = predictionsView(null, undefined, undefined, [], half(0.004))
    expect(ready.text()).not.toContain('Half marathon:')
  })

  it('holds with an answer kept from before the half and the experience', () => {
    const page = predictionsView(null, undefined, { cost: 0.034, parts: { own: 11_400 } })
    expect(lines(page).filter((line) => /marathon/i.test(line))).toEqual([
      `Marathon: ${formatPredicted(11_400, 'marathon')} with full preparation, +3\u00a0% as you train now`,
    ])
  })

  it('folds nothing away', () => {
    expect(predictionsView(null).findAllComponents({ name: 'MoreInfo' })).toHaveLength(0)
  })

  it('puts the marathon line, the error, the history and the times taken, the key sessions last', () => {
    const page = predictionsView(
      null,
      { races: 3, too_slow: 2, mean_error: 0.042 },
      { cost: 0.034, parts: { own: 11_400 } },
    )
    const marks = {
      marathon: 'Marathon:',
      accuracy: 'Average error over your',
      history: i18n.global.t('trainingStatus.predictions.historyTitle'),
      races: i18n.global.t('trainingStatus.predictions.racesTitle'),
      key: i18n.global.t('trainingStatus.predictions.keyTitle'),
    }
    const order = page
      .findAll('h3, p')
      .map((el) => Object.entries(marks).find(([, mark]) => el.text().startsWith(mark))?.[0])
      .filter(Boolean)
    expect(order).toEqual(['marathon', 'accuracy', 'history', 'races', 'key'])
  })

  it('searches an older race at the foot of the times taken, even with none yet', () => {
    const page = predictionsView(null)
    const addTitle = i18n.global.t('trainingStatus.predictions.addTitle')
    const cards = page.findAll('[data-slot="card"]')
    const card = cards.find((c) => c.find('input[type=search]').exists())!
    expect(card.find('h3').text()).toBe(i18n.global.t('trainingStatus.predictions.racesTitle'))
    expect(card.text()).toContain(addTitle)
    expect(cards.filter((c) => c.text().includes(addTitle))).toHaveLength(1)
    expect(card.findAll('ul')).toHaveLength(0)
    const search = card.findAll(':scope > div').filter((d) => d.find('input[type=search]').exists())
    expect(search).toHaveLength(1)
    expect(search[0]!.findAll('li')).toHaveLength(0)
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

// The twelve weeks differ from the four in every figure, so a card that reads them shows it.
const INTENSITY = {
  thresholds: { lt1_hr: 141.6, lt2_hr: 168.2, lt2_personal: true },
  four_weeks: { weeks: 4, seconds: [3600, 600, 300], share: [0.8, 0.13, 0.07], sessions: {} },
  twelve_weeks: { weeks: 12, seconds: [9000, 2700, 1800], share: [0.66, 0.2, 0.14], sessions: {} },
  usual: { seconds: [3000, 900, 0], weeks: 12 },
  session_days: { count: 9, last_day: '2026-12-05' },
}

describe('the balance card', () => {
  it('says where the first threshold comes from: entered, ignored, or the default', () => {
    const note = (balance: Balance) => easyThresholdNote(balance, i18n.global.t)
    expect(note(BALANCE)).toBe('Not set: 142 bpm by default.')
    expect(note({ ...BALANCE, easy_hr_entered: true })).toBe('Entered by you: 142 bpm.')
    expect(note({ ...BALANCE, easy_hr_given: 210 })).toBe(
      '210 bpm is not between your resting heart rate and your one-hour heart rate: the value is ignored.',
    )
  })
})

describe('the load page', () => {
  function loadPage(
    estimated: number,
    activities: object[] = [],
    days: object[] = [],
    changes: object = {},
  ) {
    const data = {
      status: { long_change: 0.02 },
      load: {
        days,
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
      intensity: INTENSITY,
      activities,
      ...changes,
    }
    return mount(TrainingStatusLoadView, {
      global: {
        plugins: [i18n],
        stubs: {
          StatusGate: { setup: () => ({ data }), template: '<div><slot :data="data" /></div>' },
          RouterLink: RouterLinkStub,
          TimeChart: true,
        },
      },
    })
  }

  // A field given as undefined is left out, as in a state cached before the server sent it.
  function withIntensity(fields: object) {
    const given = Object.entries({ ...INTENSITY, ...fields })
    const intensity = Object.fromEntries(given.filter(([, v]) => v !== undefined))
    return loadPage(0, [], [], { intensity })
  }

  function intensityCard(page: ReturnType<typeof loadPage>) {
    const title = (card: DOMWrapper<Element>) => card.element.querySelector('h3')?.textContent
    const cards = page
      .findAll('[data-slot="card"]')
      .filter((card) => title(card)?.trim() === 'Intensity · 4 weeks')
    expect(cards.length).toBeLessThanOrEqual(1)
    return cards[0]
  }

  function zoneRows(page: ReturnType<typeof loadPage>) {
    const texts = (row: DOMWrapper<Element>) => row.findAll('span').map((span) => span.text())
    const card = intensityCard(page)!
    return card.findAll('li').map((row) => texts(row).filter(Boolean))
  }

  function lines(page: ReturnType<typeof loadPage>) {
    const card = intensityCard(page)!
    return card.findAll('p').map((p) => p.text().replace(/\s+/g, ' '))
  }

  it('names its link to the data page by the title of that page', () => {
    const activity = { activity_id: 'b', name: 'Easy run', day: '2026-11-30', minutes: 40 }
    const page = loadPage(0, [{ ...activity, distance: 8_000, load: 50 }])
    const links = page
      .findAllComponents(RouterLinkStub)
      .filter((link) => (link.props('to') as { name?: string }).name === 'training-status-data')
    expect(links).toHaveLength(1)
    expect(links[0]!.text()).toBe('Data quality')
  })

  it('states a jump in distance as the fact measured', () => {
    expect(loadPage(0).text()).toMatch(
      /Run on .*: 24\.0 km, \+20\u00a0% against your longest run of the previous 30 days\.(?! Such)/,
    )
  })

  it('shows one intensity card, unfolded, in place of the balance and the zones cards', () => {
    const page = loadPage(0)
    expect(page.find('details').exists()).toBe(false)
    const card = intensityCard(page)
    expect(card).toBeDefined()
    const headings = page.findAll('h3').map((h) => h.text())
    expect(headings).not.toContain('Balance · 4 weeks')
    expect(page.text()).not.toContain('Time per heart rate zone')
    expect(page.text()).not.toContain('Runs:')
    expect(page.text()).not.toContain('30-minute pace')
    expect(page.text()).not.toContain('Other activities')
    expect(lines(page)).toEqual([
      'Sessions: 9 · last on Dec 5',
      'Easy up to 142 bpm, hard above 168 bpm. Upper limit estimated from your races.',
      'Not set: 142 bpm by default.',
    ])
  })

  it('draws the four weeks bar without a legend, in the hues of the zone rows', () => {
    const card = intensityCard(loadPage(0))!
    const segments = card.findAll('[title]')
    expect(segments.map((s) => s.attributes('title'))).toEqual([
      'Easy: 80\u00a0%',
      'Moderate: 13\u00a0%',
      'Hard: 7\u00a0%',
    ])
    // A legend under the bar would add its own list items.
    const dots = card.findAll('li').map((row) => row.find('[aria-hidden="true"]').classes())
    expect(dots).toHaveLength(3)
    const hue = (classes: string[]) => classes.filter((cls) => cls.startsWith('bg-'))
    expect(dots.map(hue)).toEqual(segments.map((segment) => hue(segment.classes())))
    // the share sits in its zone row alone
    for (const share of ['80\u00a0%', '13\u00a0%', '7\u00a0%']) {
      expect(card.text().split(share)).toHaveLength(2)
    }
  })

  it('writes the zone rows as running text, the usual time free to wrap at 360 dp', () => {
    const card = intensityCard(loadPage(0))!
    const list = card.get('ul')
    expect(list.classes()).not.toContain('text-caption')
    expect(list.findAll('.text-caption')).toHaveLength(0)
    const rows = list.findAll('li')
    expect(rows).toHaveLength(3)
    for (const row of rows) {
      expect(row.classes()).toContain('flex-wrap')
      const usual = row.findAll('span').find((span) => span.text().startsWith('usually'))!
      expect(usual.classes()).toContain('ms-auto')
    }
  })

  it('gives each zone its time, its share and the usual time', () => {
    expect(zoneRows(loadPage(0))).toEqual([
      ['Easy', '1\u00a0h\u00a000', '80\u00a0%', 'usually 0\u00a0h\u00a050'],
      ['Moderate', '0\u00a0h\u00a010', '13\u00a0%', 'usually 0\u00a0h\u00a015'],
      ['Hard', '0\u00a0h\u00a005', '7\u00a0%', 'usually 0\u00a0h\u00a000'],
    ])
  })

  it.each([
    ['missing', undefined],
    ['null', null],
  ])('ends each zone row at its share when the usual time is %s', (_, usual) => {
    const page = withIntensity({ usual })
    expect(zoneRows(page)).toEqual([
      ['Easy', '1\u00a0h\u00a000', '80\u00a0%'],
      ['Moderate', '0\u00a0h\u00a010', '13\u00a0%'],
      ['Hard', '0\u00a0h\u00a005', '7\u00a0%'],
    ])
    expect(intensityCard(page)!.text()).not.toContain('usually')
  })

  it('counts the sessions without a date when there is none', () => {
    const page = withIntensity({ session_days: { count: 0, last_day: null } })
    expect(lines(page)[0]).toBe('Sessions: 0')
  })

  it.each([
    ['missing', undefined],
    ['null', null],
  ])('leaves the sessions line out when the session days are %s', (_, sessionDays) => {
    const page = withIntensity({ session_days: sessionDays })
    expect(intensityCard(page)!.text()).not.toContain('Sessions')
    expect(lines(page)[0]).toBe(
      'Easy up to 142 bpm, hard above 168 bpm. Upper limit estimated from your races.',
    )
  })

  it('shows no intensity card when the state has no intensity, even with a balance', () => {
    const activity = { activity_id: 'b', name: 'Easy run', day: '2026-11-30', minutes: 40 }
    const runs = [{ ...activity, distance: 8_000, load: 50 }]
    const page = loadPage(0, runs, [], { intensity: undefined })
    expect(intensityCard(page)).toBeUndefined()
    expect(page.text()).not.toContain('142 bpm by default')
    const names = page
      .findAllComponents(RouterLinkStub)
      .map((link) => (link.props('to') as { name?: string }).name)
    expect(names).not.toContain('training-status-settings')
    const chart = page.findAll('h3').find((h) => h.text() === 'Load day by day')!
    const next = chart.element.closest('[data-slot="card"]')!.nextElementSibling
    expect(next?.querySelector('h3')?.textContent).toBe('Latest activities')
  })

  it.each([
    ['missing', undefined],
    ['null', null],
  ])('leaves the threshold note and its link out when the balance is %s', (_, balance) => {
    const page = loadPage(0, [], [], { balance })
    const card = intensityCard(page)!
    expect(card.findComponent(RouterLinkStub).exists()).toBe(false)
    expect(card.text()).not.toContain('by default')
    expect(lines(page)).toEqual([
      'Sessions: 9 · last on Dec 5',
      'Easy up to 142 bpm, hard above 168 bpm. Upper limit estimated from your races.',
    ])
  })

  it("says when the threshold is the athlete's own", () => {
    const page = loadPage(0, [], [], { balance: { ...BALANCE, easy_hr_entered: true } })
    expect(lines(page)).toContain('Entered by you: 142 bpm.')
  })

  it('leads from the threshold line to its card in the settings, with no field of its own', () => {
    const card = intensityCard(loadPage(0))!
    const link = card.getComponent(RouterLinkStub)
    expect(link.props('to')).toEqual({ name: 'training-status-settings', hash: '#easy-hr' })
    expect(link.text()).toBe(i18n.global.t('trainingStatus.balance.easy.change'))
    expect(card.find('input').exists()).toBe(false)
  })

  it('lands on the settings card that holds the field, which says the same', () => {
    const balance = { ...BALANCE, easy_hr_given: 210 }
    const page = loadPage(0, [], [], { balance })
    const link = intensityCard(page)!.getComponent(RouterLinkStub)
    const { hash } = link.props('to') as { hash: string }
    const card = mount(EasyThresholdCard, { props: { balance }, global: { plugins: [i18n] } })
    expect(card.attributes('id')).toBe(hash.slice(1))
    expect(card.find('#training-status-easy-hr').exists()).toBe(true)
    const settingsLines = card.findAll('p')
    expect(settingsLines[settingsLines.length - 1]!.text()).toBe(
      easyThresholdNote(balance, i18n.global.t),
    )
    expect(lines(page)).toContain(easyThresholdNote(balance, i18n.global.t))
  })

  it('puts the chart after the long run alerts and before the intensity card', () => {
    const activity = { activity_id: 'b', name: 'Easy run', day: '2026-11-30', minutes: 40 }
    const page = loadPage(0, [{ ...activity, distance: 8_000, load: 50 }])
    const spike = page.findAll('span').find((s) => s.text().startsWith('Run on'))
    const heading = (title: string) => page.findAll('h3').find((h) => h.text() === title)
    const order = [
      spike,
      heading('Load day by day'),
      heading('Intensity · 4 weeks'),
      heading('Latest activities'),
    ].map((node) => {
      expect(node).toBeDefined()
      return node!.element
    })
    for (let i = 1; i < order.length; i++) {
      expect(order[i - 1]!.compareDocumentPosition(order[i]!)).toBe(
        Node.DOCUMENT_POSITION_FOLLOWING,
      )
    }
    const card = (node: Element) => node.closest('[data-slot="card"]')!
    expect(card(order[1]!).nextElementSibling).toBe(card(order[2]!))
    expect(card(order[2]!).nextElementSibling).toBe(card(order[3]!))
  })

  it('chooses its period with tabs, and the chart follows', async () => {
    const days = Array.from({ length: 400 }, (_, i) => ({
      day: daysAgo(399 - i),
      load: 50,
      estimated: 0,
      short: 50,
      long: 50,
      long_low: 40,
      long_high: 60,
    }))
    const page = loadPage(0, [], days)
    const bars = () => page.findComponent(TimeChart).props('times').length
    expect(page.find('select').exists()).toBe(false)
    expect(periodTabs(page)).toEqual([
      ['3 mo', '3 months', 'false'],
      ['6 mo', '6 months', 'true'],
      ['1 yr', '1 year', 'false'],
      ['All', 'All time', 'false'],
    ])
    expect(bars()).toBe(25)

    await choosePeriod(page, '1 year')

    expect(periodTabs(page)[2]).toEqual(['1 yr', '1 year', 'true'])
    expect(bars()).toBe(52)
  })

  it('tells the share of estimated load only when there is some', () => {
    const line = 'Load estimated, last 4 weeks: 7\u00a0%'
    expect(
      loadPage(0.07)
        .findAll('p')
        .map((p) => p.text()),
    ).toContain(line)
    expect(loadPage(0).text()).not.toContain('Load estimated,')
  })
})

describe('the cards of today that open a tab', () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: ['overview', 'load', 'predictions', 'fitness', 'settings'].map((name) => ({
      path: `/${name}`,
      name: `training-status-${name}`,
      component: { render: () => null },
    })),
  })
  const href = (name: string, hash = '') => router.resolve({ name, hash }).href
  const race = { seconds: 1200, low: 1170, high: 1230, pace: 240 }

  async function today(days: object[] = [], predictions: object = {}, changes: object = {}) {
    const data = {
      status: status({ code: 'maintaining', long_change: 0.03 }),
      load: { days, previous_mean: 300, week: 330 },
      recovery: { unusual: [], tracked: 3 },
      balance: BALANCE,
      intensity: INTENSITY,
      predictions: {
        races: { '5k': race, '10k': race, half: race, marathon: race },
        evidence_day: null,
        reference_age_days: null,
        ...predictions,
      },
      suggestion: null,
      ...changes,
    }
    await router.push({ name: 'training-status-overview' })
    const page = mount(TrainingStatusOverviewView, {
      global: {
        plugins: [i18n, router],
        stubs: {
          StatusGate: { setup: () => ({ data }), template: '<div><slot :data="data" /></div>' },
          TimeChart: true,
          WhyFigures: true,
        },
      },
    })
    await flushPromises()
    return page
  }

  /** The one link that holds this text, and what a screen reader names it. */
  function linkHolding(page: ReturnType<typeof mount>, text: string) {
    const links = page.findAll('a').filter((a) => a.text().includes(text))
    expect(links).toHaveLength(1)
    const link = links[0]!
    const labelledBy = link.attributes('aria-labelledby')
    const name = labelledBy ? page.find(`[id="${labelledBy}"]`).text() : link.text()
    return { link, name }
  }

  /** The card repeats the top of the load tab: drawn from `lg` only, its display not overridden. */
  function onlyFromLarge(card: DOMWrapper<Element>) {
    expect(card.attributes('data-slot')).toBe('card')
    expect(card.classes()).toContain('hidden')
    expect(card.classes()).toContain('lg:flex')
    expect(card.classes()).not.toContain('flex')
  }

  function holdsNothingInteractive(link: DOMWrapper<Element>) {
    expect(link.findAll('a, button, details, input, select, textarea, [tabindex]')).toHaveLength(0)
  }

  /** `link` sits in the verdict card, after the verdict and before its figures; the card is no link. */
  function inVerdictCard(link: DOMWrapper<Element>) {
    const card = link.element.closest('[data-slot="card"]')!
    expect(card.tagName).toBe('DIV')
    const label = i18n.global.t('trainingStatus.status.maintaining.label')
    const verdict = [...card.querySelectorAll('span')].find((s) => s.textContent?.trim() === label)!
    const verdictAt = link.element.compareDocumentPosition(verdict)
    expect(verdictAt & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy()
    const why = card.querySelector('why-figures-stub')!
    const whyAfter = link.element.compareDocumentPosition(why) & Node.DOCUMENT_POSITION_FOLLOWING
    expect(whyAfter).toBeTruthy()
    // sized to its text, so a finger finds the row free beside it
    expect(link.element.parentElement!.classList).toContain('flex-wrap')
    expect(link.element.parentElement!.className).not.toMatch(/\bgrid\b/)
  }

  it('opens the load from the load of the week, inside the verdict card', async () => {
    const page = await today()
    const label = i18n.global.t('trainingStatus.overview.weekLoad')
    const { link } = linkHolding(page, label)
    expect(link.attributes('href')).toBe(href('training-status-load'))
    expect(link.text()).toBe(label + withUnit('+10', '%'))
    inVerdictCard(link)
    holdsNothingInteractive(link)
  })

  it('opens the load from the long-term load, inside the verdict card', async () => {
    const page = await today()
    const label = i18n.global.t('trainingStatus.overview.longLoad')
    const { link } = linkHolding(page, label)
    expect(link.attributes('href')).toBe(href('training-status-load'))
    expect(link.text()).toBe(label + withUnit('+3', '%'))
    inVerdictCard(link)
    holdsNothingInteractive(link)
  })

  it('still opens recovery on the fitness tab, inside the verdict card', async () => {
    const page = await today()
    const label = i18n.global.t('trainingStatus.overview.recovery')
    const { link } = linkHolding(page, label)
    expect(link.attributes('href')).toBe(href('training-status-fitness', '#recovery'))
    expect(link.text()).toBe(label + i18n.global.t('trainingStatus.recovery.allNormal'))
    inVerdictCard(link)
    holdsNothingInteractive(link)
  })

  it('makes the max heart rate warning one link to its settings card', async () => {
    const athlete = { hr_max: 186.4, hr_max_observed: 196, hr_max_exceeded: true }
    const page = await today([], {}, { athlete })
    const warning = i18n.global.t('trainingStatus.overview.hrMaxWarning', {
      observed: 196,
      configured: 186,
    })
    const { link } = linkHolding(page, warning)
    expect(link.attributes('href')).toBe(
      href('training-status-settings', `#${MAX_HEART_RATE_ANCHOR}`),
    )
    expect(link.attributes('data-slot')).toBe('card')
    expect(link.attributes('data-card-key')).toBe('hrMax')
    expect(link.text()).toBe(warning)
    expect(link.findAll('svg')).toHaveLength(2)
    holdsNothingInteractive(link)
  })

  function loadCardLinks(page: ReturnType<typeof mount>) {
    return page
      .findAll('a[data-slot="card"]')
      .filter((a) => a.attributes('href') === href('training-status-load'))
  }

  it('makes the whole intensity card one link to the load, named by its title', async () => {
    const page = await today()
    const title = i18n.global.t('trainingStatus.intensity.title')
    const { link, name } = linkHolding(page, title)
    expect(link.attributes('href')).toBe(href('training-status-load'))
    expect(name).toBe(title)
    expect(link.attributes('data-slot')).toBe('card')
    expect(link.text()).toContain(i18n.global.t('trainingStatus.overview.details'))
    holdsNothingInteractive(link)
    onlyFromLarge(link)
  })

  it('gives on the intensity card the four weeks bar and its legend, nothing more', async () => {
    const page = await today()
    const { link } = linkHolding(page, i18n.global.t('trainingStatus.intensity.title'))
    const texts = (row: DOMWrapper<Element>) => row.findAll('span').map((span) => span.text())
    expect(link.findAll('li').map((row) => texts(row).filter(Boolean))).toEqual([
      ['Easy', '80\u00a0%'],
      ['Moderate', '13\u00a0%'],
      ['Hard', '7\u00a0%'],
    ])
    expect(link.findAll('[title]').map((s) => s.attributes('title'))).toEqual([
      'Easy: 80\u00a0%',
      'Moderate: 13\u00a0%',
      'Hard: 7\u00a0%',
    ])
    const text = link.text()
    for (const share of ['66\u00a0%', '20\u00a0%', '14\u00a0%']) {
      expect(text).not.toContain(share)
    }
    expect(text).not.toContain('1\u00a0h\u00a000')
    expect(text).not.toContain('0\u00a0h\u00a010')
    expect(text).not.toContain('usually')
    expect(text).not.toContain('Sessions')
    expect(text).not.toContain('bpm')
    expect(link.findAll('p')).toHaveLength(0)
  })

  it('shows the intensity card from the intensity alone, without a balance', async () => {
    const page = await today([], {}, { balance: undefined })
    const { link } = linkHolding(page, i18n.global.t('trainingStatus.intensity.title'))
    expect(loadCardLinks(page)).toHaveLength(1)
    expect(loadCardLinks(page)[0]!.element).toBe(link.element)
  })

  it('shows no intensity card without an intensity, even with a balance', async () => {
    const page = await today([], {}, { intensity: undefined })
    expect(loadCardLinks(page)).toHaveLength(0)
    expect(page.text()).not.toContain(i18n.global.t('trainingStatus.intensity.title'))
  })

  it('makes the whole predictions card one link to the predictions, named by its title', async () => {
    const page = await today()
    const title = i18n.global.t('trainingStatus.predictions.title')
    const { link, name } = linkHolding(page, title)
    expect(link.attributes('href')).toBe(href('training-status-predictions'))
    expect(name).toBe(title)
    expect(link.attributes('data-slot')).toBe('card')
    expect(link.text()).toContain(i18n.global.t('trainingStatus.overview.details'))
    holdsNothingInteractive(link)
    expect(link.classes()).not.toContain('hidden')
    expect(link.classes()).toContain('flex')
  })

  // the card sits in a column of the page, so a breakpoint of the window would split the half
  // marathon over two lines in a wide app shell
  it('lays the four races of the predictions card in two columns at every width', async () => {
    const page = await today()
    const { link } = linkHolding(page, i18n.global.t('trainingStatus.predictions.title'))
    const half = i18n.global.t('trainingStatus.races.half')
    const caption = link.findAll('span').find((s) => s.text() === half)!
    const grid = caption.element.parentElement!.parentElement!
    expect(grid.querySelectorAll(':scope > div')).toHaveLength(4)
    expect(grid.classList).toContain('grid-cols-2')
    const columns = [...grid.classList].filter((c) => c.includes('grid-cols-'))
    expect(columns).toEqual(['grid-cols-2'])
  })

  it('gives the age of the last reference time the server gave, as the predictions tab does', async () => {
    const page = await today([], { evidence_day: '2020-01-01', reference_age_days: 27 })
    const { link } = linkHolding(page, i18n.global.t('trainingStatus.predictions.title'))
    expect(link.text()).toContain(
      i18n.global.t('trainingStatus.predictions.evidenceAge', { days: 27 }),
    )
  })

  it('gives no age of the last reference time when the server gave none', async () => {
    const page = await today([], { evidence_day: '2020-01-01', reference_age_days: null })
    const { link } = linkHolding(page, i18n.global.t('trainingStatus.predictions.title'))
    const ageText = i18n.global
      .t('trainingStatus.predictions.evidenceAge', { days: 0 })
      .split('0')[0]!
    expect(link.text()).not.toContain(ageText)
  })

  it('keeps the details link of the load chart, and nests no link in another', async () => {
    const page = await today()
    const chart = page
      .findAll('[data-slot="card"]')
      .find((c) => c.text().includes(i18n.global.t('trainingStatus.overview.loadChart')))!
    const details = chart.find('a')
    expect(details.text()).toBe(i18n.global.t('trainingStatus.overview.details'))
    expect(details.attributes('href')).toBe(href('training-status-load'))
    expect(page.findAll('a a')).toHaveLength(0)
    onlyFromLarge(chart)
  })

  it('cuts the tallest days of a history too short for weeks, and no week', async () => {
    async function cap(count: number) {
      const days = Array.from({ length: count }, (_, i) => ({
        day: new Date(Date.UTC(2026, 9, 1 + i)).toISOString().slice(0, 10),
        load: i === 3 ? 400 : 30,
        estimated: 0,
        short: 30,
        long: 30,
        long_low: 25,
        long_high: 35,
      }))
      return (await today(days)).findComponent(TimeChart).props('capQuantile')
    }
    expect(await cap(10)).toBe(0.98)
    expect(await cap(120)).toBeUndefined()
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
  'today.disclaimer',
  'today.load',
  'today.pause.explain',
  'week.replan',
  'raceGoal.hint',
  'overview.weekLoadHint',
  'overview.longLoadHint',
]

function holds(catalogue: unknown, key: string): boolean {
  let node = catalogue
  for (const part of key.split('.')) {
    if (typeof node !== 'object' || node === null || !(part in node)) return false
    node = (node as Record<string, unknown>)[part]
  }
  return true
}

function unlabelledFolds(source: string): string[] {
  return [...source.matchAll(/<MoreInfo\b[^>]*>/g)]
    .map((tag) => tag[0])
    .filter((tag) => !/\s:label=/.test(tag))
}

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
    expect(FOLDED_AWAY.filter((key) => holds(catalogue, key))).toEqual([])
  })

  it.each([
    'views/TrainingStatusLoadView.vue',
    'views/TrainingStatusFitnessView.vue',
    'views/TrainingStatusPredictionsView.vue',
    'components/RecoverySection.vue',
    'views/TrainingStatusActivityView.vue',
  ])('folds nothing away in %s', (file) => {
    const source = readFileSync(join(process.cwd(), 'src/features/trainingStatus', file), 'utf8')
    expect(source).not.toContain('<MoreInfo')
  })

  it('needs every fold-out to say what it holds', () => {
    const english = JSON.parse(readFileSync(join(LOCALES, 'en', 'trainingStatus.json'), 'utf8'))
    expect(english).not.toHaveProperty('more')
  })

  it('tells a fold-out without a label from one with a label', () => {
    expect(unlabelledFolds('<MoreInfo v-if="shown">')).toEqual(['<MoreInfo v-if="shown">'])
    const labelled = '<MoreInfo\n  v-if="shown"\n  :label="why"\n>'
    expect(unlabelledFolds(labelled)).toEqual([])
  })

  it('offers no fold-out without a label and no "learn more" on its screens', () => {
    const dir = join(process.cwd(), 'src/features/trainingStatus')
    const sources = readdirSync(dir, { recursive: true, encoding: 'utf8' })
      .filter((file) => /\.(vue|ts)$/.test(file))
      .map((file) => ({ file, source: readFileSync(join(dir, file), 'utf8') }))
    expect(sources.length).toBeGreaterThan(0)
    const unlabelled = sources.filter(({ source }) => unlabelledFolds(source).length > 0)
    expect(unlabelled.map(({ file }) => file)).toEqual([])
    const english = readFileSync(join(LOCALES, 'en', 'trainingStatus.json'), 'utf8')
    const said = [english, ...sources.map(({ source }) => source)]
    expect(said.filter((text) => /learn more/i.test(text))).toEqual([])
  })
})

const N = '\u00a0'
const RULES = {
  load_high: 0.55,
  load_low: 0.35,
  load_very_low: 0.3,
  very_low_days: 14,
  trend_up: 0.05,
  trend_down: 0.1,
  idle_days: 14,
  break_days: 10,
  hold_days: 3,
  sleep_deficit_minutes: 45,
  fatigue_high: 4,
}
const WEEK = `Last 7 days: +12${N}% | Light week below -35${N}% | Watch your fatigue above +55${N}% with a sign of fatigue`
const TREND = `4-week trend: +3${N}% | Load rising above +5${N}% | Load falling below -10${N}%`
const ILLNESS_USUAL = `Usually: 50${N}bpm | Alert above 58${N}bpm`
const HOLDS = "It changes if today's figures hold for 3 days"

/** A response as the engine sends it: today's figures equal those of the day that gave the status. */
function response(
  fields: Partial<StatusLabel>,
  more: Partial<TrainingStatus> = {},
): TrainingStatus {
  return {
    status: status({
      code: 'maintaining',
      reasons: ['load_stable'],
      rules: RULES,
      short_ratio: 1.12,
      long_change: 0.03,
      level_change: null,
      basis: { day: '2026-11-26', short_ratio: 1.12, long_change: 0.03 },
      ...fields,
    }),
    load: { week: 377, previous_weeks: [490, 316, 515, 529], previous_mean: 462.6 },
    ...more,
  } as TrainingStatus
}

const CATALOG = join(process.cwd(), 'src/i18n/locales/en/trainingStatus.json')
const MESSAGES: unknown = JSON.parse(readFileSync(CATALOG, 'utf8'))

// The English message with each parameter put in by name: a misnamed one shows as undefined.
function fakeT(key: string, named: Record<string, unknown> = {}): string {
  let message = MESSAGES
  for (const part of key.split('.').slice(1)) {
    message = (message as Record<string, unknown>)[part]
  }
  if (typeof message !== 'string') throw new Error(`no English message for ${key}`)
  return message.replace(/\{(\w+)\}/g, (_, name: string) => String(named[name]))
}

function why(data: TrainingStatus): StatusWhy | null {
  return statusWhy(data, fakeT, 'en')
}

function lines(data: TrainingStatus): string[] {
  return why(data)!.lines.map((line) => [line.text, ...line.details].join(' | '))
}

describe('the figures behind the status', () => {
  it('sets the last seven days beside each of the four weeks before, oldest on the left', () => {
    const data = response({})
    expect(why(data)!.bars).toEqual([
      { label: 'W-4', value: '529', height: 1, recent: false },
      { label: 'W-3', value: '515', height: 515 / 529, recent: false },
      { label: 'W-2', value: '316', height: 316 / 529, recent: false },
      { label: 'W-1', value: '490', height: 490 / 529, recent: false },
      { label: '7 d', value: '377', height: 377 / 529, recent: true },
    ])
    expect(data.load!.previous_weeks).toEqual([490, 316, 515, 529])
  })

  it('gives a steady load with the thresholds that would change it', () => {
    expect(lines(response({}))).toEqual([WEEK, TREND])
  })

  it('gives no level to a status that does not rest on it', () => {
    const data = response(
      { level_change: 0.2 },
      { predictions: { reference_age_days: 12 } as TrainingStatus['predictions'] },
    )
    expect(lines(data)).toEqual([WEEK, TREND])
  })

  it('gives a falling usual load', () => {
    const data = response({ code: 'easing', reasons: ['load_falling'], long_change: -0.14 })
    expect(lines(data)[1]).toContain(`4-week trend: -14${N}%`)
    expect(why(data)!.bars).toHaveLength(5)
  })

  it('gives a light week', () => {
    const data = response({ code: 'recovery', reasons: ['load_below_usual'], short_ratio: 0.62 })
    expect(lines(data)[0]).toContain(`Last 7 days: -38${N}%`)
    expect(lines(data)).toHaveLength(2)
  })

  it('adds the level and the age of the reference time to a rising load', () => {
    const data = response(
      { code: 'building', reasons: ['load_rising'], level_change: 0.2 },
      { predictions: { reference_age_days: 12 } as TrainingStatus['predictions'] },
    )
    expect(lines(data)).toEqual([
      WEEK,
      TREND,
      `Level: +22${N}% over 6 weeks`,
      'Days since the last reference time: 12',
    ])
  })

  it('leaves out the level while the history is too short to give it', () => {
    const data = response(
      { code: 'productive', reasons: ['load_rising', 'performance_rising'] },
      { predictions: { reference_age_days: 5 } as TrainingStatus['predictions'] },
    )
    expect(lines(data)).toEqual([WEEK, TREND, 'Days since the last reference time: 5'])
  })

  it('gives each recovery marker behind strain signals as it was on the day of the alert', () => {
    const data = response(
      {
        code: 'strain_signals',
        tone: 'watch',
        reasons: [
          'load_above_usual',
          'hrv_below_range',
          'resting_hr_elevated',
          'fatigue_reported',
          'sleep_below_usual',
        ],
        basis: {
          day: '2026-11-26',
          short_ratio: 1.12,
          long_change: 0.03,
          hrv: { recent: Math.log(42), nights: 7, low: Math.log(45), high: Math.log(70) },
          resting_hr: { recent: 56, baseline: 50, nights: 7 },
          sleep: { recent: 6 * 3600, baseline: 7.5 * 3600, nights: 7 },
          fatigue: { recent: 4.2, today: 5, days: 3, high: true },
        },
      },
      {
        recovery: {
          hrv: { recent: Math.log(60), nights: 7 },
          resting_hr: { recent: 48, baseline: 50, nights: 7 },
        } as TrainingStatus['recovery'],
      },
    )
    expect(lines(data)).toEqual([
      WEEK,
      TREND,
      `HRV, 7 nights: 42${N}ms | Your usual range: 45 to 70 ms`,
      `Resting pulse, 7 nights: 56${N}bpm | Usually: 50${N}bpm`,
      `Sleep, 7 nights: 6${N}h${N}00 | Usually: 7${N}h${N}30`,
      'Rated fatigue, recent average: 4.2',
    ])
  })

  it('gives a high HRV behind strain signals', () => {
    const data = response({
      code: 'strain_signals',
      reasons: ['load_above_usual', 'hrv_above_range', 'fatigue_reported'],
      basis: {
        day: '2026-11-26',
        short_ratio: 1.12,
        long_change: 0.03,
        hrv: { recent: Math.log(80), nights: 7, low: Math.log(45), high: Math.log(70) },
      },
    })
    expect(lines(data)).toEqual([
      WEEK,
      TREND,
      `HRV, 7 nights: 80${N}ms | Your usual range: 45 to 70 ms`,
    ])
  })

  it('gives the break before the load of a return', () => {
    const data = response({
      code: 'returning',
      reasons: ['after_break'],
      basis: {
        day: '2026-11-26',
        short_ratio: 1.12,
        long_change: 0.03,
        break_days: 12,
        break_last_day: '2026-11-10',
      },
    })
    expect(lines(data)).toEqual(['Break of 12 days, up to Nov 10', WEEK, TREND])
  })

  it('gives each cause of a loss of form, without the load bars', () => {
    const data = response({
      code: 'detraining',
      reasons: ['load_very_low'],
      basis: {
        day: '2026-11-26',
        short_ratio: 0.1,
        long_change: -0.4,
        idle_days: 16,
        very_low: true,
      },
    })
    expect(lines(data)).toEqual([
      'No activity for 16 days',
      `Under 30${N}% of your usual load for 14 days`,
    ])
    expect(why(data)!.bars).toEqual([])
  })

  it('gives the resting pulse of the nights of an illness alert, with the usual and the limit', () => {
    const basis = {
      day: '2026-11-26',
      short_ratio: 1.12,
      long_change: 0.03,
      resting_hr_nights: [61, 64],
      resting_hr_limit: 58.4,
      resting_hr: { recent: 54, baseline: 50, nights: 7 },
    }
    const data = response({
      code: 'possible_illness',
      tone: 'alert',
      reasons: ['resting_hr_acute'],
      basis,
    })
    expect(lines(data)).toEqual([
      `Resting pulse, nights of the alert: 61 and 64${N}bpm | ${ILLNESS_USUAL}`,
    ])
    expect(why(data)!.bars).toEqual([])
    const oneNight = { ...basis, resting_hr_nights: [null, 64] }
    expect(lines(response({ code: 'possible_illness', basis: oneNight }))).toEqual([
      `Resting pulse, night of the alert: 64${N}bpm | ${ILLNESS_USUAL}`,
    ])
    const noNight = { ...basis, resting_hr_nights: [null, null] }
    expect(lines(response({ code: 'possible_illness', basis: noNight }))).toEqual([
      `Resting pulse, nights of the alert: not measured | ${ILLNESS_USUAL}`,
    ])
  })

  it('gives the dates of a declared pause', () => {
    const pause = { id: 'p', first_day: '2026-11-20', last_day: '2026-12-05' }
    const data = response({ code: 'paused', reasons: ['pause_declared'] }, { pause })
    expect(lines(data)).toEqual(['Break declared since Nov 20 | Until Dec 5'])
    expect(lines(response({ code: 'paused' }, { pause: { ...pause, last_day: null } }))).toEqual([
      'Break declared since Nov 20',
    ])
  })

  it('opens nothing while the data is too thin for a status', () => {
    expect(why(response({ code: 'insufficient_data', reasons: ['short_history'] }))).toBeNull()
  })

  it('gives the figures of the day that gave a held status, and how long the new ones must last', () => {
    const data = response({
      code: 'recovery',
      reasons: ['load_below_usual', 'status_held'],
      short_ratio: 0.82,
      long_change: -0.02,
      basis: { day: '2026-11-26', short_ratio: 0.62, long_change: -0.06 },
    })
    const held = `Status of Nov 26: 7 days -38${N}%, trend -6${N}% | ${HOLDS}`
    const all = lines(data)
    expect(all[0]).toContain(`Last 7 days: -18${N}%`)
    expect(all[1]).toContain(`4-week trend: -2${N}%`)
    expect(all[2]).toBe(held)
    expect(all).toHaveLength(3)
  })

  it('gives only the day of a held loss of form, its own lines holding the figures', () => {
    const data = response({
      code: 'detraining',
      reasons: ['load_very_low', 'status_held'],
      basis: { day: '2026-11-26', short_ratio: 0, long_change: -0.4, idle_days: 16 },
    })
    expect(lines(data)).toEqual([`Status of Nov 26 | ${HOLDS}`, 'No activity for 16 days'])
  })

  it('gives the day of a held alert with no time for it to clear', () => {
    const data = response({
      code: 'strain_signals',
      reasons: ['load_above_usual', 'fatigue_reported', 'status_held'],
      basis: { day: '2026-11-26', short_ratio: 1.6, long_change: 0.04 },
    })
    expect(lines(data)).toContain(`Alert of Nov 26: 7 days +60${N}%, trend +4${N}%`)
    expect(lines(data).join()).not.toContain('changes')
  })

  it('gives only the day of a held illness alert, with no time and no load', () => {
    const data = response({
      code: 'possible_illness',
      reasons: ['resting_hr_acute', 'status_held'],
      basis: {
        day: '2026-11-26',
        short_ratio: 1.12,
        long_change: 0.03,
        resting_hr_nights: [61, 64],
      },
    })
    expect(lines(data)).toEqual([
      'Alert of Nov 26',
      `Resting pulse, nights of the alert: 61 and 64${N}bpm`,
    ])
  })

  it('drops each line whose figures a response from before them lacks', () => {
    const old = { day: '2026-11-26', short_ratio: 1.12, long_change: 0.03 }
    const returning = response({ code: 'returning', reasons: ['after_break'], basis: old })
    expect(lines(returning)).toEqual([WEEK, TREND])
    const detraining = response({ code: 'detraining', reasons: ['load_very_low'], basis: old })
    expect(why(detraining)).toBeNull()
    const illness = response({
      code: 'possible_illness',
      reasons: ['resting_hr_acute'],
      basis: old,
    })
    expect(why(illness)).toBeNull()
    const bare = response(
      {
        code: 'building',
        rules: undefined,
        basis: undefined,
        reasons: ['load_rising', 'status_held'],
      },
      { load: undefined },
    )
    expect(lines(bare)).toEqual([`4-week trend: +3${N}%`])
    expect(why(bare)!.bars).toEqual([])
  })

  it('gives no change of the last seven days without four weeks of load before them', () => {
    const data = response(
      { code: 'returning', reasons: ['after_break'], short_ratio: 0 },
      {
        load: {
          week: 120,
          previous_weeks: [0, 0, 0, 0],
          previous_mean: 0,
        } as TrainingStatus['load'],
      },
    )
    expect(lines(data)).toEqual([TREND])
    expect(why(data)!.bars.map((bar) => bar.value)).toEqual(['0', '0', '0', '0', '120'])
  })

  it('adds the markers of today that call for caution', () => {
    const data = response(
      { caution: true, tone: 'watch', reasons: ['load_stable', 'sleep_below_usual'] },
      {
        recovery: {
          hrv: { recent: Math.log(60), nights: 7, low: Math.log(45), high: Math.log(70) },
          sleep: { recent: 6.5 * 3600, baseline: 7.5 * 3600, nights: 7 },
          fatigue: { recent: 4.2, today: 5, days: 3, high: true },
        } as TrainingStatus['recovery'],
      },
    )
    expect(lines(data)).toEqual([
      WEEK,
      TREND,
      `Sleep, 7 nights: 6${N}h${N}30 | Usually: 7${N}h${N}30`,
    ])
    const tired = response(
      { caution: true, tone: 'watch', reasons: ['load_stable', 'fatigue_reported'] },
      { recovery: data.recovery },
    )
    expect(lines(tired)[2]).toBe('Rated fatigue, recent average: 4.2 | Today: 5')
  })
})

const LOCALES = join(process.cwd(), 'src/i18n/locales')
// A status keeps an advice line only when it is an alert.
const ALERT_CODES = ['possible_illness', 'strain_signals']

describe.each(readdirSync(LOCALES))('the %s training status catalog', (locale) => {
  const path = join(LOCALES, locale, 'trainingStatus.json')
  const catalog = JSON.parse(readFileSync(path, 'utf8')) as {
    status: Record<string, { action?: string }>
    overview: { hrMaxWarning: string }
    data: { methods: Record<string, string> }
    load: { estimatedShare: string }
  }

  it('gives an advice line to the alert statuses only', () => {
    const advised = Object.entries(catalog.status)
      .filter(([, status]) => 'action' in status)
      .map(([code]) => code)
    expect(advised.sort()).toEqual(ALERT_CODES)
  })

  it('states the max heart rate warning with the two readings and nothing to do', () => {
    expect(catalog.overview.hrMaxWarning.match(/\{\w+\}/g)).toEqual(['{observed}', '{configured}'])
    expect(catalog.overview.hrMaxWarning).not.toMatch(/raise|relevez/i)
  })

  it('names the load assumed from the duration alone', () => {
    expect(catalog.data.methods.assumed).toEqual(expect.any(String))
  })

  it('counts every load estimated without heart rate in the share, with its figure', () => {
    expect(catalog.load.estimatedShare.match(/\{\w+\}/g)).toEqual(['{share}'])
  })
})

describe.each([
  ['en', 'From duration alone', 'Load estimated, last 4 weeks: {share}'],
  ['fr', "D'après la durée seule", 'Charge estimée, 4 dernières semaines : {share}'],
])('the %s load labels', (locale, assumed, estimatedShare) => {
  const path = join(LOCALES, locale, 'trainingStatus.json')
  const catalog = JSON.parse(readFileSync(path, 'utf8')) as {
    data: { methods: Record<string, string> }
    load: { estimatedShare: string }
  }

  it('name the assumed load and the share of every load estimated without heart rate', () => {
    expect(catalog.data.methods.assumed).toBe(assumed)
    expect(catalog.load.estimatedShare).toBe(estimatedShare)
  })
})

describe('the data page', () => {
  function dataPage(label: StatusLabel, pending = 0, activities: ActivitySummary[] = []) {
    const data = {
      status: label,
      activities_total: 148,
      activities_pending: pending,
      activities,
    }
    return mount(TrainingStatusDataView, {
      global: {
        plugins: [i18n],
        stubs: {
          StatusGate: { setup: () => ({ data }), template: '<div><slot :data="data" /></div>' },
          RouterLink: RouterLinkStub,
        },
      },
    })
  }

  function summary(name: string, fields: Partial<ActivitySummary> = {}): ActivitySummary {
    return {
      activity_id: `id-${name}`,
      day: '2026-11-30',
      name,
      sport: 'running',
      sub_sport: 'generic',
      minutes: 45,
      distance: 9_000,
      ascent: 40,
      load: 61,
      method: 'strap',
      uncertainty: 0,
      hr_source: 'strap',
      hr_score: 1,
      speed_score: 1,
      flags: [],
      hard: false,
      race: false,
      is_race: null,
      ignored: false,
      low: 40,
      high: 21,
      fast_seconds: 300,
      fast_metres: 1_200,
      ...fields,
    }
  }

  function card(page: ReturnType<typeof dataPage>, title: string) {
    return page
      .findAll('[data-slot="card"]')
      .find((found) => found.find('h3').exists() && found.find('h3').text() === title)
  }

  function linksIn(page: ReturnType<typeof dataPage>, found: DOMWrapper<Element>) {
    return page
      .findAllComponents(RouterLinkStub)
      .filter((link) => found.element.contains(link.element))
  }

  function opened(page: ReturnType<typeof dataPage>, found: DOMWrapper<Element>) {
    return linksIn(page, found).map((link) => link.props('to'))
  }

  const SPIKE: DataFlag = { channel: 'hr', name: 'spike', seconds: 25 }
  const RELIABLE = status({ confidence: 'high', confidence_measures: null })

  function tiles(page: ReturnType<typeof dataPage>) {
    const found = page.findAllComponents(StatTile)
    return found.map((tile) => [tile.props('label'), tile.props('value'), tile.props('hint')])
  }

  it('leads with the confidence label and the three figures that gave it', () => {
    const label = status({
      confidence: 'medium',
      confidence_measures: { strap_share: 0.758, estimated_share: 0.04, night_markers: 2 },
    })
    const page = dataPage(label)
    expect(page.find('[data-slot="badge"]').text()).toBe('Partial data')
    expect(tiles(page).slice(0, 3)).toEqual([
      ['Load from chest strap', formatPercent(0.758), 'Last 28 days'],
      ['Load estimated', formatPercent(0.04), 'Last 28 days'],
      ['Night markers tracked', '2/3', undefined],
    ])
    expect(page.text().match(/Last 28 days/g)).toHaveLength(2)
    expect(tiles(page).map(([label]) => label)).not.toContain('Wrist sensor')
  })

  it('shows no share without any load over the 28 days', () => {
    const label = status({
      confidence: 'medium',
      confidence_measures: { strap_share: null, estimated_share: null, night_markers: 3 },
    })
    expect(tiles(dataPage(label)).slice(0, 3)).toEqual([
      ['Load from chest strap', '–', 'Last 28 days'],
      ['Load estimated', '–', 'Last 28 days'],
      ['Night markers tracked', '3/3', undefined],
    ])
  })

  it.each([undefined, null])('shows the label alone from a copy without figures (%s)', (gone) => {
    const page = dataPage(status({ confidence: 'high', confidence_measures: gone }))
    expect(page.find('[data-slot="badge"]').text()).toBe('Reliable data')
    expect(page.text()).not.toContain('Last 28 days')
    expect(tiles(page)).toEqual([])
  })

  it('says how many activities are analysed only while some still wait', () => {
    const label = status({ confidence: 'high', confidence_measures: null })
    expect(tiles(dataPage(label))).toEqual([])
    expect(tiles(dataPage(label, 1))).toEqual([
      ['Activities analysed', formatNumber(147), `Out of ${formatNumber(148)}`],
    ])
  })

  it('puts to check the activities with a fault set aside or a load not measured as is', () => {
    const quiet = Array.from({ length: 12 }, (_, i) => summary(`quiet-${i}`, { method: 'optical' }))
    const page = dataPage(RELIABLE, 0, [
      summary('strap-fault', { flags: [SPIKE] }),
      summary('strap-clean'),
      summary('optical-clean', { method: 'optical' }),
      summary('pace', { method: 'pace' }),
      summary('typical', { method: 'typical' }),
      summary('assumed', { method: 'assumed' }),
      ...quiet,
      summary('repaired-late', { method: 'repaired' }),
    ])
    const block = card(page, 'To check (5)')
    expect(block).toBeDefined()
    expect(opened(page, block!)).toEqual(
      ['strap-fault', 'pace', 'typical', 'assumed', 'repaired-late'].map((name) => ({
        name: 'training-status-activity',
        params: { id: `id-${name}` },
      })),
    )
    expect(block!.text()).toContain('Heart rate spikes (25\u00a0s)')
  })

  it('shows no block to check when every load was measured and nothing set aside', () => {
    const page = dataPage(RELIABLE, 0, [
      summary('strap-clean'),
      summary('optical-clean', { method: 'optical' }),
    ])
    expect(card(page, 'Recent activities')).toBeDefined()
    expect(page.text()).not.toContain('To check')
    expect(page.findAll('[data-slot="card"]')).toHaveLength(1)
  })

  it('opens the analysis from the whole row, with no other link and no zone split', () => {
    const tempo = summary('Tempo', { method: 'pace', race: true, load: 87, flags: [SPIKE] })
    const page = dataPage(RELIABLE, 0, [tempo, summary('Easy')])
    const recent = card(page, 'Recent activities')!
    const links = linksIn(page, recent)
    expect(opened(page, recent)).toEqual([
      { name: 'training-status-activity', params: { id: 'id-Tempo' } },
      { name: 'training-status-activity', params: { id: 'id-Easy' } },
    ])
    expect(recent.findAll('li > a')).toHaveLength(2)
    const row = links[0]!.text()
    const shown = ['Tempo', 'Race', 'From pace', formatNumber(87), 'Running', 'Heart rate spikes']
    for (const part of shown) expect(row).toContain(part)
    expect(row).toContain(formatMinutes(45))
    expect(row).toContain(withUnit(formatNumber(9, 1), 'km'))
    expect(recent.text()).not.toMatch(/Easy \d|sustained|fast|Analysis/)
  })

  it('names a load assumed from the duration on its row, with the warning badge', () => {
    const page = dataPage(RELIABLE, 0, [summary('Swim', { method: 'assumed', sport: 'swimming' })])
    const badge = card(page, 'Recent activities')!
      .findAll('[data-slot="badge"]')
      .find((b) => b.text() === 'From duration alone')
    expect(badge).toBeDefined()
    expect(badge!.attributes('data-variant')).toBe('warning')
  })
})

describe('the endurance pace of a run without blocks', () => {
  const PACES = {
    threshold: 250,
    vo2max_slow: 214,
    vo2max_fast: 205,
    easy: 330,
    endurance_slow: 355,
    endurance_fast: 308,
  }
  const RANGE = `Between ${formatPaceKm(355)} and ${formatPaceKm(308)}`
  const long = (fields: Partial<SuggestedDay>) =>
    planned('2026-12-06', { kind: 'long', minutes: 80, distance_km: 16, km: 16, ...fields })
  const hills = { ...VO2MAX, type: 'hills' as const, pace_slow: null, pace_fast: null }
  const EASY = planned('2026-12-03', { reasons: [{ code: 'after_session' }] })
  const OPTIONAL = planned('2026-12-03', { optional: true })
  const LONG = long({ session: null, reasons: [{ code: 'long_basis', recent_km: 14, cap_km: 16 }] })
  const HILLY = long({ session: null, reasons: [{ code: 'long_hills' }, { code: 'long_basis' }] })

  function card(day: SuggestedDay, paces: object = PACES) {
    const suggestion = {
      day: day.day,
      signals: [],
      held: [],
      week: { start: '2026-11-30', done_days: [] },
      days: [day],
      done_today: null,
      paces,
      moves: [],
      strength: { sessions: [] },
    } as unknown as Suggestion
    return mount(TodayCard, {
      props: { suggestion },
      global: { plugins: [i18n], stubs: { RouterLink: { template: '<a><slot /></a>' } } },
    })
  }

  function header(day: SuggestedDay, paces: object = PACES) {
    const data = {
      suggestion: { day: day.day, week: weekOf(day.day), days: [day], done_today: null, paces },
    }
    sessionStatus = data
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/', component: { render: () => null } }],
    })
    return mount(TrainingStatusSessionView, {
      global: {
        plugins: [i18n, router],
        stubs: {
          StatusGate: { setup: () => ({ data }), template: '<div><slot :data="data" /></div>' },
          RouterLink: true,
          SendToWatch: true,
        },
      },
    })
      .find('header')
      .text()
  }

  it('is written under an easy run, an optional one and a long run without blocks, on the card and the page', () => {
    for (const day of [EASY, OPTIONAL, LONG]) {
      expect(card(day).text()).toContain(RANGE)
      expect(header(day)).toContain(RANGE)
    }
  })

  it('is one pace when both ends are the same', () => {
    const usual = { ...PACES, endurance_slow: 363, endurance_fast: 363 }
    expect(card(EASY, usual).text()).toContain(`At ${formatPaceKm(363)}`)
    expect(header(EASY, usual)).toContain(`At ${formatPaceKm(363)}`)
    expect(card(EASY, usual).text()).not.toContain('Between')
  })

  it('leaves a session its own line alone', () => {
    const day = planned('2026-12-03', { kind: 'quality', session: VO2MAX })
    const own = `Between ${formatPaceKm(214)} and ${formatPaceKm(205)}`
    for (const text of [card(day).text(), header(day)]) {
      expect(text).toContain(own)
      expect(text).not.toContain(RANGE)
      expect(text.split('Between')).toHaveLength(2)
    }
  })

  it('is not written on a hill session nor on a hilly long run', () => {
    const climbs = planned('2026-12-03', { kind: 'quality', session: hills })
    for (const day of [climbs, HILLY]) {
      expect(card(day).text()).not.toContain(RANGE)
      expect(header(day)).not.toContain(RANGE)
    }
  })

  it('writes no line, and no 0:00, without the fields', () => {
    for (const paces of [{ ...PACES, endurance_slow: null, endurance_fast: null }, { easy: 330 }]) {
      for (const text of [card(EASY, paces).text(), header(LONG, paces)]) {
        expect(text).not.toContain('Between')
        expect(text).not.toContain('At ')
        expect(text).not.toContain('0:00')
      }
    }
  })

  it('names the days that carry it', () => {
    expect([EASY, OPTIONAL, LONG].map(carriesEndurance)).toEqual([true, true, true])
    const session = planned('2026-12-03', { kind: 'quality', session: VO2MAX })
    const rest = planned('2026-12-03', { kind: 'rest' })
    const race = planned('2026-12-03', { kind: 'race' })
    const steady = long({ session: STEADY })
    expect([HILLY, session, rest, race, steady].map(carriesEndurance)).toEqual([
      false,
      false,
      false,
      false,
      false,
    ])
  })

  it('marks the range on the axis of a session, at the height of its middle', () => {
    expect(easyMark(PACES)).toEqual([355, 308])
    expect(easyMark({ ...PACES, endurance_slow: 363, endurance_fast: 363 })).toEqual([363])
    expect(easyMark({ ...PACES, endurance_slow: null, endurance_fast: null })).toEqual([330])
    expect(easyMark({ easy: 330 })).toEqual([330])
    const { bars, ticks } = sessionProfile(VO2MAX, easyMark(PACES))
    expect(ticks[0]).toEqual({ paces: [355, 308], height: 205 / 331.5 })
    expect(bars.find((b) => b.kind === 'warmup')!.height).toBeCloseTo(205 / 331.5)
  })
})
