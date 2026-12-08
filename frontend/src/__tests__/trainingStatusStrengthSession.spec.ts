import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { defineComponent, h, ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'

import type {
  Move,
  StrengthBlock,
  StrengthExercise,
  StrengthSession,
  SuggestedDay,
  Suggestion,
  TrainingStatus,
} from '@/features/trainingStatus/types'

import i18n, { loadLocaleMessages } from '@/i18n'
import MoveMenu from '@/features/trainingStatus/components/MoveMenu.vue'
import SendToWatch from '@/features/trainingStatus/components/SendToWatch.vue'
import TrainingStatusStrengthView from '@/features/trainingStatus/views/TrainingStatusStrengthView.vue'
import { strengthPlacement, strengthVerdict } from '@/features/trainingStatus/utils/suggestion'
import { apiFetch, HttpError } from '@/services/http'

interface StrengthTexts {
  label: string
  loads: { barbell: string; heavy_dumbbells: string }
  exercises: { deadlift: string; split_squat: string }
  cues: { deadlift: string }
}

/** Read from disk: an import goes through the vue-i18n plugin, which compiles each text. */
function strengthTexts(locale: string): StrengthTexts {
  const file = resolve(
    dirname(fileURLToPath(import.meta.url)),
    '../i18n/locales',
    locale,
    'trainingStatus.json',
  )
  return JSON.parse(readFileSync(file, 'utf8')).strength
}

let status: TrainingStatus | undefined
let garminLinked = true
const move = { mutate: vi.fn<(arg: unknown, options?: unknown) => void>(), isPending: ref(false) }
const cancel = { mutate: vi.fn<(arg: unknown, options?: unknown) => void>(), isPending: ref(false) }
const notify = vi.fn<(kind: string, message: string) => void>()

vi.mock('@/features/trainingStatus/composables/useTrainingStatus', async (importOriginal) => ({
  ...(await importOriginal<
    typeof import('@/features/trainingStatus/composables/useTrainingStatus')
  >()),
  useTrainingStatusQuery: () => ({
    data: ref(status),
    isPending: ref(false),
    isError: ref(false),
    refetch: vi.fn<() => void>(),
  }),
  useMoveSessionMutation: () => move,
  useCancelMoveMutation: () => cancel,
}))
vi.mock('@/composables/useToasts', () => ({
  useToasts: () => ({ success: vi.fn<() => void>(), error: vi.fn<() => void>(), notify }),
}))
vi.mock('@/features/auth/composables/useCurrentUser', () => ({
  useCurrentUser: () => ({ data: ref({ isGarminConnectLinked: garminLinked }) }),
}))
// The real service, mutation and button run; only the network answer is faked.
vi.mock('@/services/http', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/services/http')>()),
  apiFetch: vi.fn<typeof apiFetch>(),
}))
// The menu primitives render open, so that the menu's days and actions can be read and picked.
vi.mock('@/components/ui/dropdown-menu', () => {
  const pass = (tag: string) =>
    defineComponent({
      setup:
        (_, { slots }) =>
        () =>
          h(tag, slots.default?.()),
    })
  return {
    DropdownMenu: pass('div'),
    DropdownMenuTrigger: pass('div'),
    DropdownMenuContent: pass('div'),
    DropdownMenuLabel: pass('div'),
    DropdownMenuSeparator: pass('hr'),
    DropdownMenuItem: defineComponent({
      emits: ['select'],
      setup:
        (_, { slots, emit }) =>
        () =>
          h('div', { role: 'menuitem', onClick: () => emit('select') }, slots.default?.()),
    }),
  }
})

const TUESDAY = '2026-12-01'
const FRIDAY = '2026-12-04'

function exercise(fields: Partial<StrengthExercise>): StrengthExercise {
  return {
    code: 'split_squat',
    load: 'bodyweight',
    sets: 3,
    reps: 8,
    seconds: null,
    is_per_side: false,
    reserve: null,
    hold_seconds: null,
    rest_seconds: 60,
    during_rest: null,
    ...fields,
  }
}

/** The heavy exercise of a session sent now, the calves done in its rests. */
const HEAVY_WITH_CALVES = exercise({
  load: 'dumbbells',
  reps: 8,
  seconds: 35,
  is_per_side: true,
  reserve: 3,
  rest_seconds: 120,
  during_rest: exercise({
    code: 'single_leg_calf_raise',
    load: 'dumbbells',
    sets: 2,
    reps: 8,
    seconds: 40,
    is_per_side: true,
    hold_seconds: 3,
    rest_seconds: 30,
  }),
})

/** A whole session, its six blocks in the order they are done. */
const BLOCKS: StrengthBlock[] = [
  {
    kind: 'warmup',
    exercises: [exercise({ code: 'leg_swings', sets: 1, reps: 10, rest_seconds: 0 })],
  },
  { kind: 'plyometric', exercises: [exercise({ code: 'jump_squat', sets: 3, reps: 5 })] },
  {
    kind: 'strength',
    exercises: [
      exercise({
        load: 'heavy_dumbbells',
        reps: 6,
        is_per_side: true,
        reserve: 2,
        rest_seconds: 120,
      }),
    ],
  },
  { kind: 'calf', exercises: [exercise({ code: 'single_leg_calf_raise', hold_seconds: 2 })] },
  {
    kind: 'ankle',
    exercises: [exercise({ code: 't_rotation_balance', sets: 2, reps: 6, is_per_side: true })],
  },
  {
    kind: 'core',
    exercises: [
      exercise({ code: 'side_plank', sets: 2, reps: null, seconds: 30, is_per_side: true }),
    ],
  },
]

function strength(slot: 'a' | 'b', day: string, fields: Partial<StrengthSession> = {}) {
  const session: StrengthSession = {
    slot,
    day,
    is_done: false,
    is_heavy: true,
    is_light: false,
    minutes: 40,
    stage: 'heavy',
    reasons: [],
    blocks: BLOCKS,
    move_days: [],
    ...fields,
  }
  return session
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

function week(sessions: StrengthSession[], fields: Partial<Suggestion> = {}): Suggestion {
  return {
    day: TUESDAY,
    signals: [],
    held: [],
    week: {
      start: '2026-11-30',
      done_days: [],
      target: 600,
      projected: 700,
      projected_km: 60,
      mode: 'normal',
    },
    days: [
      planned(TUESDAY),
      planned('2026-12-02'),
      planned('2026-12-03'),
      planned(FRIDAY),
      planned('2026-12-05'),
      planned('2026-12-06'),
    ],
    done_today: null,
    paces: { threshold: 250, vo2max_slow: 214, vo2max_fast: 205, easy: 331 },
    moves: [],
    strength: { sessions },
    ...fields,
  }
}

const router = createRouter({
  history: createMemoryHistory(),
  routes: [
    { path: '/week', name: 'training-status-week', component: { render: () => null } },
    {
      path: '/strength/:slot',
      name: 'training-status-strength',
      component: { render: () => null },
    },
  ],
})

let wrapper: ReturnType<typeof mount> | undefined

beforeEach(() => {
  move.mutate.mockReset()
  cancel.mutate.mockReset()
  notify.mockReset()
  garminLinked = true
  // 204: the session is already on the calendar, so no job is followed.
  vi.mocked(apiFetch).mockReset()
  vi.mocked(apiFetch).mockResolvedValue(undefined)
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
})

async function mountPage(slot: string, suggestion: Suggestion | null) {
  status = { activities_pending: 0, load: {}, suggestion } as unknown as TrainingStatus
  setActivePinia(createPinia())
  await router.push({ name: 'training-status-strength', params: { slot } })
  wrapper = mount(TrainingStatusStrengthView, {
    global: { plugins: [i18n, router, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
  })
  await flushPromises()
  return wrapper
}

function rows(w: ReturnType<typeof mount>) {
  return w.findAll('[data-test="exercise"]')
}

/** What a row of the page says, part by part. */
function parts(w: ReturnType<typeof mount>, index: number) {
  const row = rows(w)[index]!
  const one = (test: string) => {
    const found = row.find(`[data-test="${test}"]`)
    return found.exists() ? found.text() : null
  }
  return {
    label: one('label'),
    dose: one('dose'),
    details: row.findAll('[data-test="detail"]').map((d) => d.text()),
    cue: one('cue'),
  }
}

describe('the strength session page', () => {
  it('shows the six blocks of the session in the order they are done', async () => {
    const w = await mountPage('a', week([strength('a', TUESDAY)]))

    expect(w.findAll('[data-test="block"]').map((b) => b.find('h4').text())).toEqual([
      'Warm-up',
      'Jumps',
      'Strength',
      'Calves',
      'Balance',
      'Core',
    ])
  })

  it('writes the calves done during the rests of the heavy exercise under it, with their dose', async () => {
    const blocks: StrengthBlock[] = [{ kind: 'strength', exercises: [HEAVY_WITH_CALVES] }]
    const w = await mountPage('a', week([strength('a', TUESDAY, { blocks })]))

    expect(rows(w)).toHaveLength(1)
    expect(parts(w, 0)).toEqual({
      label: 'Split squat with dumbbells',
      dose: '3 × 35\u00a0s per side · ≈ 8 reps',
      details: ['keep 3 reps in reserve', 'rest 2\u00a0min'],
      cue: 'Front knee over the foot, chest up.',
    })
    const resting = rows(w)[0]!.find('[data-test="during-rest"]')
    expect(resting.findAll('span').map((s) => s.text())).toEqual([
      'During the rest: Single-leg calf raise with dumbbells',
      '2 × 40\u00a0s per side · ≈ 8 reps',
      'hold 3\u00a0s at the top',
    ])
    expect(rows(w)[0]!.find('[data-test="during-rest-hold"]').text()).toBe(
      'hold 3\u00a0s at the top',
    )
  })

  it('stacks the dose under the name, the rest exercise set apart and indented below', async () => {
    const blocks: StrengthBlock[] = [{ kind: 'strength', exercises: [HEAVY_WITH_CALVES] }]
    const w = await mountPage('a', week([strength('a', TUESDAY, { blocks })]))
    const row = rows(w)[0]!
    const label = row.get('[data-test="label"]')
    const dose = row.get('[data-test="dose"]')
    const resting = row.get('[data-test="during-rest"]')
    const [restLabel, restDose] = resting.findAll('span')
    const tokens = (classes: string[]) => classes.filter((c) => c.startsWith('text-'))

    expect({
      labelOwnLine: label.element.parentElement === row.element,
      doseUnderLabel: label.element.nextElementSibling === dose.element,
      label: tokens(label.classes()),
      dose: tokens(dose.classes()),
      details: row.findAll('[data-test="detail"]').map((d) => tokens(d.classes())),
      cue: tokens(row.get('[data-test="cue"]').classes()),
      restOwnBlock: resting.element.parentElement === row.element,
      restIndented: resting.classes().some((c) => /^(ps|ms)-/.test(c)),
      restOnOneLine: resting.classes('justify-between'),
      restLabel: restLabel!.text(),
      restDoseUnderLabel: restLabel!.element.nextElementSibling === restDose!.element,
      restDose: restDose!.text(),
    }).toEqual({
      labelOwnLine: true,
      doseUnderLabel: true,
      label: ['text-item-title'],
      dose: ['text-item-title'],
      details: [['text-body'], ['text-body']],
      cue: ['text-hint'],
      restOwnBlock: true,
      restIndented: true,
      restOnOneLine: false,
      restLabel: 'During the rest: Single-leg calf raise with dumbbells',
      restDoseUnderLabel: true,
      restDose: '2 × 40\u00a0s per side · ≈ 8 reps',
    })
  })

  it('writes the calves done during the rests in French', async () => {
    const blocks: StrengthBlock[] = [{ kind: 'strength', exercises: [HEAVY_WITH_CALVES] }]
    await loadLocaleMessages('fr')
    i18n.global.locale.value = 'fr'
    try {
      const w = await mountPage('a', week([strength('a', TUESDAY, { blocks })]))

      expect(rows(w)[0]!.find('[data-test="during-rest"] span').text()).toBe(
        'Pendant le repos : Mollets sur une jambe avec haltères',
      )
    } finally {
      i18n.global.locale.value = 'en'
    }
  })

  it('still shows a copy kept offline from before, with its calves and balance blocks and no rest exercise', async () => {
    const old = BLOCKS.map((b) => ({
      ...b,
      exercises: b.exercises.map((e) => {
        const kept: Partial<StrengthExercise> = { ...e }
        delete kept.during_rest
        return kept
      }),
    })) as unknown as StrengthBlock[]
    const w = await mountPage('a', week([strength('a', TUESDAY, { blocks: old })]))

    expect(w.findAll('[data-test="block"]')).toHaveLength(6)
    expect(rows(w)).toHaveLength(6)
    expect(w.find('[data-test="during-rest"]').exists()).toBe(false)
    expect(parts(w, 3)).toMatchObject({ label: 'Single-leg calf raise', dose: '3 × 8' })
    expect(parts(w, 4).label).toBe('T balance with rotation')
  })

  it('names the session, says it is for tonight and how long it lasts', async () => {
    const w = await mountPage('a', week([strength('a', TUESDAY)]))

    expect(w.find('h3').text()).toBe('Strength A')
    expect(w.find('[data-test="when"]').text()).toBe('Tonight · 40\u00a0min')
    expect(w.text()).not.toContain('Session done')
  })

  it('names the day of a session to come on another day, and says when it is done', async () => {
    const w = await mountPage('b', week([strength('b', FRIDAY, { is_done: true })]))

    expect(w.find('[data-test="when"]').text()).toBe('4 Friday · 40\u00a0min')
    expect(w.text()).toContain('Session done')
  })

  it('writes an exercise with its name, its equipment, its dose, reserve, rest and cue', async () => {
    const w = await mountPage('a', week([strength('a', TUESDAY)]))

    expect(parts(w, 2)).toEqual({
      label: 'Split squat with heavy dumbbells',
      dose: '3 × 6 per side',
      details: ['keep 2 reps in reserve', 'rest 2\u00a0min'],
      cue: 'Front knee over the foot, chest up.',
    })
  })

  it('names no equipment for an exercise done with the body alone', async () => {
    const bodyweight: StrengthBlock = { kind: 'strength', exercises: [exercise({})] }
    const w = await mountPage('a', week([strength('a', TUESDAY, { blocks: [bodyweight] })]))

    expect(parts(w, 0)).toEqual({
      label: 'Split squat',
      dose: '3 × 8',
      details: ['rest 1\u00a0min'],
      cue: 'Front knee over the foot, chest up.',
    })
  })

  it("writes the name, equipment and cue of an exercise as the language's own texts say them", async () => {
    const deadlift = exercise({ code: 'deadlift', load: 'barbell', rest_seconds: 0 })
    const { label, exercises, loads, cues } = strengthTexts('de')
    await loadLocaleMessages('de')
    i18n.global.locale.value = 'de'
    try {
      const w = await mountPage(
        'b',
        week([strength('b', TUESDAY, { blocks: [{ kind: 'strength', exercises: [deadlift] }] })]),
      )

      expect(parts(w, 0)).toMatchObject({
        label: label.replace('{name}', exercises.deadlift).replace('{load}', loads.barbell),
        cue: cues.deadlift,
      })
    } finally {
      i18n.global.locale.value = 'en'
    }
  })

  it('lets a language put the equipment before the name of the exercise', async () => {
    const nl = strengthTexts('nl')
    await loadLocaleMessages('nl')
    i18n.global.mergeLocaleMessage('nl', {
      trainingStatus: { strength: { label: '{load}: {name}' } },
    })
    i18n.global.locale.value = 'nl'
    try {
      const w = await mountPage('a', week([strength('a', TUESDAY)]))

      expect(parts(w, 2).label).toBe(`${nl.loads.heavy_dumbbells}: ${nl.exercises.split_squat}`)
    } finally {
      i18n.global.locale.value = 'en'
    }
  })

  it('counts an exercise held for a time in seconds, never in repetitions', async () => {
    const w = await mountPage('a', week([strength('a', TUESDAY)]))

    expect(parts(w, 5).dose).toBe('2 × 30\u00a0s per side')
    expect(rows(w)[5]!.text()).not.toMatch(/rep/i)
  })

  it('gives no reserve line when the server sends none', async () => {
    const w = await mountPage('a', week([strength('a', TUESDAY)]))

    expect(parts(w, 1).details).toEqual(['rest 1\u00a0min'])
    expect(parts(w, 2).details).toContain('keep 2 reps in reserve')
  })

  it('gives no rest line for an exercise with no rest', async () => {
    const w = await mountPage('a', week([strength('a', TUESDAY)]))

    expect(parts(w, 0).details).toEqual([])
    expect(rows(w)[0]!.text()).not.toContain('rest')
    expect(parts(w, 1).details).toEqual(['rest 1\u00a0min'])
  })

  it('gives the hold of an exercise held at the top', async () => {
    const w = await mountPage('a', week([strength('a', TUESDAY)]))

    expect(parts(w, 3).details).toEqual(['hold 2\u00a0s at the top', 'rest 1\u00a0min'])
  })

  it('writes the dose alone for an exercise the texts do not know', async () => {
    const unknown = exercise({
      code: 'not_in_the_texts' as unknown as StrengthExercise['code'],
      rest_seconds: 0,
    })
    const w = await mountPage(
      'a',
      week([strength('a', TUESDAY, { blocks: [{ kind: 'core', exercises: [unknown] }] })]),
    )

    expect(rows(w)).toHaveLength(1)
    expect(parts(w, 0)).toEqual({ label: null, dose: '3 × 8', details: [], cue: null })
  })

  it('still opens on a session with no block', async () => {
    const w = await mountPage('a', week([strength('a', TUESDAY, { blocks: [] })]))

    expect(w.find('h3').text()).toBe('Strength A')
    expect(w.findAll('[data-test="block"]')).toHaveLength(0)
  })

  it('says there is no session, with the way back to the week, for a slot not in the list', async () => {
    for (const [slot, suggestion] of [
      ['b', week([strength('a', TUESDAY)])],
      ['c', week([strength('a', TUESDAY)])],
      ['a', null],
    ] as const) {
      const w = await mountPage(slot, suggestion)

      expect(w.text()).toContain('No strength session to come this week')
      expect(w.find('h3').exists()).toBe(false)
      await w.get('button[aria-label="Back"]').trigger('click')
      await flushPromises()
      expect(router.currentRoute.value.name).toBe('training-status-week')
      w.unmount()
    }
    wrapper = undefined
  })

  it('tells a learning session with the count the server sends, before it is done', async () => {
    const lead = { stage: 'lead_in' as const, is_heavy: false }
    const w = await mountPage(
      'a',
      week([strength('a', TUESDAY, { ...lead, reasons: [{ code: 'lead_in', left: 3 }] })]),
    )

    expect(w.find('[data-test="verdict"]').text()).toBe(
      'Learning session: light loads, learning the movements. 3 learning sessions left, this one included.',
    )
  })

  it('drops the count of a learning or return session once it is done', async () => {
    const done = strength('a', TUESDAY, {
      stage: 'lead_in',
      is_heavy: false,
      is_done: true,
      reasons: [{ code: 'lead_in', left: 3 }],
    })
    const returned = strength('b', FRIDAY, {
      stage: 'lead_in',
      is_heavy: false,
      is_done: true,
      reasons: [{ code: 'return', left: 2 }],
    })
    const w = await mountPage('a', week([done, returned]))

    expect(w.find('[data-test="verdict"]').text()).toBe('Learning session.')
    expect(w.text()).not.toContain('left')
    expect(strengthVerdict(done)).toBe('lead_in')
    expect(strengthVerdict({ ...returned, is_done: false })).toEqual({ code: 'return', left: 2 })
  })

  it('keeps a return session done a return session, not a learning one', async () => {
    const returned = strength('b', FRIDAY, {
      stage: 'lead_in',
      is_heavy: false,
      is_done: true,
      reasons: [{ code: 'return', left: 2 }],
    })
    const w = await mountPage('b', week([returned]))

    expect(w.find('[data-test="verdict"]').text()).toBe('Return session.')
    expect(w.text()).not.toContain('left')
    expect(strengthVerdict(returned)).toBe('return')
  })

  it('says today, not tonight, of a session done today', async () => {
    const w = await mountPage('a', week([strength('a', TUESDAY, { is_done: true })]))

    expect(w.find('[data-test="when"]').text()).toBe('Today · 40\u00a0min')
    expect(w.text()).toContain('Session done')
  })

  it('writes the kind of a heavy session on the page', async () => {
    const w = await mountPage('a', week([strength('a', TUESDAY)]))

    expect(w.find('[data-test="verdict"]').text()).toBe('Heavy session.')
  })

  it('tells a lighter, a heavy and a regular session apart', () => {
    expect(strengthVerdict(strength('a', TUESDAY, { is_light: true }))).toBe('light')
    expect(strengthVerdict(strength('a', TUESDAY))).toBe('heavy')
    expect(strengthVerdict(strength('a', TUESDAY, { is_heavy: false }))).toBe('normal')
  })

  it('explains nothing of the load when there is no heavy load at hand', async () => {
    const w = await mountPage(
      'a',
      week([
        strength('a', TUESDAY, {
          is_heavy: false,
          reasons: [{ code: 'no_heavy_load', left: null }],
        }),
      ]),
    )
    const verdict = w.find('[data-test="verdict"]')
    const button = w.findComponent(SendToWatch).element

    expect(verdict.text()).toBe('Regular session.')
    expect(w.text()).not.toContain('the load stays moderate')
    expect(w.text()).not.toContain('no_heavy_load')
    expect(verdict.element.closest('header')!.nextElementSibling).toBe(button)
    expect(button.nextElementSibling).toBe(w.find('[data-test="block"]').element)
  })

  it('says nothing of the load for a light session the server sends without that reason', async () => {
    const lead = strength('a', TUESDAY, {
      stage: 'lead_in',
      is_heavy: false,
      reasons: [{ code: 'lead_in', left: 2 }],
    })
    const w = await mountPage('a', week([lead]))

    expect(w.text()).not.toContain('the load stays moderate')
  })

  it('writes the line of each reason the session falls on its day', async () => {
    for (const [code, line] of [
      ['moved', 'You moved it here.'],
      ['preferred', 'Your usual day.'],
      ['after_quality', 'After your hard session: your legs will have time before the next one.'],
      [
        'eve_of_quality',
        'The day before a hard session: no other free day this week. You can move it.',
      ],
    ] as const) {
      const reasons = [{ code, left: null }]
      const w = await mountPage('a', week([strength('a', TUESDAY, { reasons })]))

      expect(w.find('[data-test="placement"]').text()).toBe(line)
      w.unmount()
    }
    wrapper = undefined
  })

  it('says why the session falls on its day', async () => {
    const reasons = [
      { code: 'light_week' as const, left: null },
      { code: 'after_quality' as const, left: null },
    ]
    const w = await mountPage('a', week([strength('a', TUESDAY, { reasons, is_light: true })]))

    expect(w.find('[data-test="placement"]').text()).toBe(
      'After your hard session: your legs will have time before the next one.',
    )
    expect(w.find('[data-test="verdict"]').text()).toBe('Lighter week: fewer sets and jumps.')
    expect(strengthPlacement(strength('a', TUESDAY, { reasons }))).toEqual(reasons[1])
    expect(strengthPlacement(strength('a', TUESDAY, { reasons: [reasons[0]!] }))).toBeUndefined()
  })

  const watchButton = (w: ReturnType<typeof mount>) =>
    w.findAll('button').filter((b) => b.text() === 'Send to my watch')
  const sendLine = (w: ReturnType<typeof mount>) =>
    w.findComponent(SendToWatch).find('[role="status"]').text()

  it("sends today's session, not the run, to the watch: the slot of the page", async () => {
    const doneA = strength('a', '2026-11-30', { is_done: true })
    const w = await mountPage('b', week([doneA, strength('b', TUESDAY)]))

    expect(watchButton(w)).toHaveLength(1)
    await watchButton(w)[0]!.trigger('click')
    await flushPromises()

    expect(apiFetch).toHaveBeenCalledWith('/garmin/workouts/today/strength/b', { method: 'POST' })
    const paths = vi.mocked(apiFetch).mock.calls.map(([path]) => path)
    expect(paths).not.toContain('/garmin/workouts/today')
    expect(sendLine(w)).toBe('This session is already on your watch.')
    expect(notify).not.toHaveBeenCalled()
  })

  it('puts the button under the heading, before the blocks, its outcome below it', async () => {
    const w = await mountPage('b', week([strength('b', TUESDAY)]))
    await watchButton(w)[0]!.trigger('click')
    await flushPromises()

    const button = watchButton(w)[0]!.element
    const send = w.findComponent(SendToWatch)
    const line = send.find('[role="status"]')
    const block = w.get('[data-test="block"]').element
    const follows = (a: Element, b: Element) =>
      a.compareDocumentPosition(b) === Node.DOCUMENT_POSITION_FOLLOWING
    expect({
      afterHeading: follows(w.get('[data-test="verdict"]').element, button),
      beforeBlocks: follows(button, block),
      lineUnderButton:
        line.exists() &&
        follows(button, line.element) &&
        send.classes('flex-col') &&
        !send.classes('flex-col-reverse'),
      lineBeforeBlocks: line.exists() && follows(line.element, block),
    }).toEqual({
      afterHeading: true,
      beforeBlocks: true,
      lineUnderButton: true,
      lineBeforeBlocks: true,
    })
    expect(notify).not.toHaveBeenCalled()
  })

  it('writes each outcome in the line under the button, the strength page as the run', async () => {
    const w = await mountPage('b', week([strength('b', TUESDAY)]))
    await watchButton(w)[0]!.trigger('click')
    await flushPromises()
    await watchButton(w)[0]!.trigger('click')
    await flushPromises()
    const strengthLine = sendLine(w)
    w.unmount()
    wrapper = undefined
    const run = mount(SendToWatch, {
      global: { plugins: [i18n, [VueQueryPlugin, { queryClient: new QueryClient() }]] },
    })
    await run.get('button').trigger('click')
    await flushPromises()

    expect(strengthLine).toBe('This session is already on your watch.')
    expect(run.get('[role="status"]').text()).toBe('This session is already on your watch.')
    expect(notify).not.toHaveBeenCalled()
    run.unmount()
  })

  it('says a send is under way, never sent, when another send holds the watch', async () => {
    const OTHER = '0b7a0c1e-0000-4000-8000-0000000000f9'
    vi.mocked(apiFetch).mockImplementation(async (path) => {
      if (path === `/jobs/${OTHER}`) {
        return { id: OTHER, kind: 'garmin_sync_workout', status: 'succeeded' }
      }
      const type = 'urn:endurain:error:conflict'
      throw new HttpError(409, 'Conflict', null, type, null, [], null, OTHER)
    })
    const w = await mountPage('b', week([strength('b', TUESDAY)]))

    await watchButton(w)[0]!.trigger('click')
    await flushPromises()

    expect(sendLine(w)).toBe('A send is already in progress.')
    expect(notify).not.toHaveBeenCalled()
    expect(w.text()).not.toContain('Session sent')
    const paths = vi.mocked(apiFetch).mock.calls.map(([path]) => path)
    expect(paths).not.toContain(`/jobs/${OTHER}`)
  })

  it('sends session A from its own page', async () => {
    const w = await mountPage('a', week([strength('a', TUESDAY), strength('b', FRIDAY)]))

    await watchButton(w)[0]!.trigger('click')
    await flushPromises()

    expect(apiFetch).toHaveBeenCalledWith('/garmin/workouts/today/strength/a', { method: 'POST' })
  })

  it('offers no watch button on another day, once done, or without Garmin', async () => {
    const cases: [string, Suggestion, boolean][] = [
      ['another day', week([strength('a', TUESDAY), strength('b', FRIDAY)]), true],
      ['done', week([strength('b', TUESDAY, { is_done: true })]), true],
      ['no Garmin', week([strength('b', TUESDAY)]), false],
    ]
    for (const [label, suggestion, linked] of cases) {
      garminLinked = linked
      const w = await mountPage('b', suggestion)

      const shown = {
        label,
        blocks: w.findAll('[data-test="block"]').length,
        button: w.findComponent(SendToWatch).exists(),
      }
      expect(shown).toEqual({ label, blocks: BLOCKS.length, button: false })
      w.unmount()
    }
    wrapper = undefined
    expect(apiFetch).not.toHaveBeenCalled()
  })

  it('offers no watch button on the page of a slot without a session', async () => {
    const w = await mountPage('b', week([strength('a', TUESDAY)]))

    expect(w.text()).toContain('No strength session to come this week')
    expect(w.findComponent(SendToWatch).exists()).toBe(false)
  })
})

describe('the move menu of a strength session', () => {
  const MOVE: Move = { id: '0b7a0c1e-0000-4000-8000-0000000000f4', role: 'strength_b', day: FRIDAY }

  function mountMenu(suggestion: Suggestion, name?: string) {
    wrapper = mount(MoveMenu, {
      props: { suggestion, day: FRIDAY, role: 'strength_b' as const, ...(name ? { name } : {}) },
      global: { plugins: [i18n] },
    })
    return wrapper
  }

  // Today's run is done; the session was moved to Friday, and the server keeps it off Saturday.
  const kept = [TUESDAY, '2026-12-02', '2026-12-03', FRIDAY, '2026-12-06']
  const ranToday = week([strength('b', FRIDAY, { move_days: kept })], { moves: [MOVE] })
  ranToday.days[0] = { ...ranToday.days[0]!, is_done: true }

  it('offers the evening of a day already run, and moves the session there', async () => {
    const w = mountMenu(ranToday, 'Strength B')

    const items = w.findAll('[role="menuitem"]')
    expect(items.map((i) => i.text())).toEqual([
      '1 Tuesday',
      '2 Wednesday',
      '3 Thursday',
      '6 Sunday',
      'Put back',
    ])
    await items[0]!.trigger('click')
    expect(move.mutate).toHaveBeenCalledWith(
      { role: 'strength_b', day: TUESDAY },
      expect.anything(),
    )
  })

  it('puts a moved session back', async () => {
    const w = mountMenu(ranToday, 'Strength B')

    const items = w.findAll('[role="menuitem"]')
    await items[items.length - 1]!.trigger('click')
    expect(cancel.mutate).toHaveBeenCalledWith(MOVE.id, expect.anything())
  })

  it('names the session its button moves, the run keeping the plain name', () => {
    const named = mountMenu(ranToday, 'Strength B')
    expect(named.find('button').attributes('aria-label')).toBe('Move Strength B to…')
    named.unmount()

    const plain = mountMenu(ranToday)
    expect(plain.find('button').attributes('aria-label')).toBe('Move to…')
  })
})
