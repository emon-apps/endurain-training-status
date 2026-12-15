import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { h, nextTick, onMounted } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { QueryClient, useQuery, VueQueryPlugin } from '@tanstack/vue-query'
import {
  createMemoryHistory,
  createRouter,
  type Router,
  RouterView,
  type RouteRecordRaw,
} from 'vue-router'

import type { Suggestion } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import appRouter from '@/router'
import WeekPager from '@/features/trainingStatus/components/WeekPager.vue'
import TrainingStatusView from '@/features/trainingStatus/views/TrainingStatusView.vue'

// How many times each page was mounted, by route name.
let mounts: Record<string, number> = {}

// Every page shows the same places a finger may start from, under the name of its route.
function page(name: string) {
  return {
    setup() {
      onMounted(() => {
        mounts[name] = (mounts[name] ?? 0) + 1
      })
    },
    template: `<div data-page="${name}">
      <p data-test="plain">a card</p>
      <input data-test="text-box" />
      <textarea data-test="text-area"></textarea>
      <select data-test="list"><option>1</option></select>
      <div data-test="editable" contenteditable="true"><span>draft</span></div>
      <div data-swipe="chart"><svg data-test="chart"></svg></div>
      <ol><li data-test="row">a session</li></ol>
    </div>`,
  }
}

// The module's routes as the app declares them, each page on a stub unless `pages` names it, each redirect kept.
const moduleRoute = appRouter.options.routes.find((r) => r.path === '/training-status')
function stubbed(child: RouteRecordRaw, pages: Record<string, unknown>): RouteRecordRaw {
  if (child.redirect) return { path: child.path, name: child.name, redirect: child.redirect }
  const name = String(child.name)
  const component = pages[name] ?? page(name)
  return { path: child.path, name: child.name, component } as RouteRecordRaw
}

type Mounted = ReturnType<typeof mount>
const mounted: Mounted[] = []

// The browser's idle callbacks, run only when a test says the browser is idle or the deadline has passed.
let idle = new Map<number, { run: IdleRequestCallback; timeout: number | undefined }>()
let idleId = 0

/** The deadline of each idle callback still waiting. */
function asked() {
  return [...idle.values()].map((entry) => entry.timeout)
}

/** The browser goes idle once: the callbacks waiting now run, not those they ask for. */
async function whenIdle() {
  const waiting = [...idle.values()]
  idle = new Map()
  waiting.forEach((entry) => entry.run({ didTimeout: true, timeRemaining: () => 0 }))
  await flushPromises()
}

/** The browser stays idle until nothing waits. */
async function settle() {
  for (let round = 0; round < 5 && idle.size; round += 1) await whenIdle()
}

// jsdom has no `matchMedia`; the app asks it whether motion is reduced.
let reducedMotion = false
beforeEach(() => {
  reducedMotion = false
  mounts = {}
  idle = new Map()
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: query === '(prefers-reduced-motion: reduce)' && reducedMotion,
    media: query,
  }))
  vi.stubGlobal('requestIdleCallback', (run: IdleRequestCallback, options?: IdleRequestOptions) => {
    idleId += 1
    idle.set(idleId, { run, timeout: options?.timeout })
    return idleId
  })
  vi.stubGlobal('cancelIdleCallback', (id: number) => idle.delete(id))
})

afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  document.querySelectorAll('header[data-test="bar"]').forEach((bar) => bar.remove())
})

/**
 * The module mounted on `path`.
 * @param pages Pages in place of the stubs, by route name.
 * @param beforeMount Run once the router is made, before the app is mounted: where the app hooks its own.
 */
async function shell(
  path: string,
  pages: Record<string, unknown> = {},
  beforeMount: (router: Router) => void = () => {},
) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/training-status',
        component: TrainingStatusView,
        children: (moduleRoute?.children ?? []).map((child) => stubbed(child, pages)),
      },
    ],
  })
  beforeMount(router)
  await router.push(path)
  const queryClient = new QueryClient()
  const wrapper = mount(
    { render: () => h(RouterView) },
    {
      global: { plugins: [i18n, router, createPinia(), [VueQueryPlugin, { queryClient }]] },
      attachTo: document.body,
    },
  )
  mounted.push(wrapper)
  await flushPromises()
  const replace = vi.spyOn(router, 'replace')
  const push = vi.spyOn(router, 'push')
  return { wrapper, router, replace, push, queryClient }
}

interface Stroke {
  pointerType?: string
  /** Where the finger goes down: the `data-test` of an element of the page. */
  on?: string
  /** Run with the finger halfway, before it comes up. */
  midway?: (target: Element) => void | Promise<void>
}

/** A touch event, with the fingers still on the screen once it is dispatched. */
function touch(target: Element, type: string, fingers: number) {
  const event = new Event(type, { bubbles: true })
  Object.defineProperty(event, 'touches', { value: Array.from({ length: fingers }) })
  target.dispatchEvent(event)
}

/**
 * A finger down mid-screen, moved and lifted `dx` pixels across from there; jsdom is 1024 pixels wide. A finger also
 * fires touch events, after the pointer events, as a phone does.
 */
function finger(w: Mounted, stroke: Stroke = {}) {
  const { pointerType = 'touch', on = 'plain' } = stroke
  // On the tab shown, not on a tab drawn beside it.
  const all = w.findAll(`[data-test="${on}"]`)
  const found = all.find((el) => !el.element.closest('[inert]'))!.element
  const target = found.firstElementChild ?? found
  function at(type: string, x: number) {
    const init = { bubbles: true, pointerId: 1, isPrimary: true, pointerType }
    target.dispatchEvent(new PointerEvent(type, { ...init, clientX: x, clientY: 300 }))
  }
  at('pointerdown', 500)
  if (pointerType === 'touch') touch(target, 'touchstart', 1)
  return {
    target,
    async move(dx: number) {
      at('pointermove', 500 + dx)
      await nextTick()
    },
    async up(dx: number) {
      at('pointerup', 500 + dx)
      if (pointerType === 'touch') touch(target, 'touchend', 0)
      await flushPromises()
    },
  }
}

const band = () => document.querySelector<HTMLElement>('[data-testid="tab-band"]')

/**
 * The end of a CSS transition, which jsdom never fires: by default the band's own `transform`.
 * @param propertyName The property whose transition ended.
 * @param on Where it ended; the band when not given.
 */
async function land(propertyName = 'transform', on: Element | null = band()) {
  if (!on) return
  const end = new Event('transitionend', { bubbles: true })
  Object.defineProperty(end, 'propertyName', { value: propertyName })
  on.dispatchEvent(end)
  await flushPromises()
}

/** A whole stroke, and the slide that follows it once the finger is up. */
async function swipe(w: Mounted, dx: number, stroke: Stroke = {}) {
  const f = finger(w, stroke)
  await f.move(dx / 2)
  await stroke.midway?.(f.target)
  await f.up(dx)
  await land()
}

/** Where the band of pages is drawn, as far as the finger moved it. */
function shift() {
  return band()?.style.transform
}

/** The pages drawn, by route name, the page of the tab first. */
function drawn() {
  return [...document.querySelectorAll('[data-page]')].map((el) => el.getAttribute('data-page'))
}

/** The page of the tab shown, out of the pages drawn. */
function shown() {
  return [...document.querySelectorAll('[data-page]')]
    .filter((el) => !el.closest('[inert]'))
    .map((el) => el.getAttribute('data-page'))
}

/** The pages drawn beside the page of the tab shown, in the order of the tabs. */
function besides() {
  return [...document.querySelectorAll('[data-testid="tab-peer"] [data-page]')].map((el) =>
    el.getAttribute('data-page'),
  )
}

describe('swiping the tabs', () => {
  it('opens the next tab to the left and the previous one to the right, in place of the page', async () => {
    const { wrapper, router, replace, push } = await shell('/training-status/planning')

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-load')
    await swipe(wrapper, 120)
    await swipe(wrapper, 120)
    expect(router.currentRoute.value.name).toBe('training-status-week')

    expect(replace).toHaveBeenCalledTimes(3)
    expect(push).not.toHaveBeenCalled()
  })

  it('does nothing to the right of the first tab', async () => {
    const { wrapper, router, replace } = await shell('/training-status/overview')

    await swipe(wrapper, 120)
    expect(router.currentRoute.value.name).toBe('training-status-overview')
    expect(replace).not.toHaveBeenCalled()
    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-week')
  })

  it('does nothing to the left of the last tab', async () => {
    const { wrapper, router, replace } = await shell('/training-status/fitness')

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-fitness')
    expect(replace).not.toHaveBeenCalled()
    await swipe(wrapper, 120)
    expect(router.currentRoute.value.name).toBe('training-status-predictions')
  })

  it.each([
    ['the session', '/training-status/session', 'training-status-session'],
    ['a strength session', '/training-status/strength/a', 'training-status-strength'],
    ['an activity', '/training-status/activity/7', 'training-status-activity'],
    ['the data', '/training-status/data', 'training-status-data'],
  ])('does nothing on %s, a page without a tab, either way', async (_what, path, name) => {
    const { wrapper, router, replace, push } = await shell(path)

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe(name)
    await swipe(wrapper, 120)
    expect(router.currentRoute.value.name).toBe(name)

    expect(replace).not.toHaveBeenCalled()
    expect(push).not.toHaveBeenCalled()
    await settle()
    expect(drawn()).toEqual([name])
  })

  it.each([
    ['a text box', 'text-box'],
    ['a text area', 'text-area'],
    ['a list', 'list'],
    ['an editable block', 'editable'],
    ['a chart with a cursor', 'chart'],
  ])('leaves a drag that starts in %s to it', async (_what, on) => {
    const { wrapper, router } = await shell('/training-status/planning')

    await swipe(wrapper, -120, { on })
    expect(router.currentRoute.value.name).toBe('training-status-planning')

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-load')
  })

  it.each(['mouse', 'pen'])('leaves a %s drag to text selection', async (pointerType) => {
    const { wrapper, router } = await shell('/training-status/planning')

    await swipe(wrapper, -120, { pointerType })
    expect(router.currentRoute.value.name).toBe('training-status-planning')

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-load')
  })

  it('does not change tab when another finger goes down outside the page meanwhile', async () => {
    const { wrapper, router } = await shell('/training-status/planning')
    const second = () => {
      const init = { bubbles: true, pointerId: 2, isPrimary: false, pointerType: 'touch' }
      document.body.dispatchEvent(new PointerEvent('pointerdown', init))
      document.body.dispatchEvent(new PointerEvent('pointerup', init))
    }

    await swipe(wrapper, -120, { midway: second })
    expect(router.currentRoute.value.name).toBe('training-status-planning')

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-load')
  })

  it('stops watching for other fingers when the trace ends and when the page leaves', async () => {
    const { wrapper } = await shell('/training-status/planning')
    const add = vi.spyOn(window, 'addEventListener')
    const remove = vi.spyOn(window, 'removeEventListener')
    // In capture both ways: a listener added in one phase is only removed in the same phase.
    const watchers = () =>
      add.mock.calls.filter(([type, , capture]) => type === 'pointerdown' && capture === true)
    const released = (listener: unknown) =>
      remove.mock.calls.some(
        ([type, fn, capture]) => type === 'pointerdown' && fn === listener && capture === true,
      )

    await swipe(wrapper, -120)
    expect(watchers()).toHaveLength(1)
    expect(released(watchers()[0]![1])).toBe(true)

    mounted.splice(mounted.indexOf(wrapper), 1)
    await swipe(wrapper, -120, { midway: () => wrapper.unmount() })
    expect(watchers()).toHaveLength(2)
    expect(released(watchers()[1]![1])).toBe(true)
    add.mockRestore()
    remove.mockRestore()
  })

  it('drops a trace the browser cancelled, even if the same finger comes up after', async () => {
    const { wrapper, router } = await shell('/training-status/planning')
    const cancel = (target: Element) => {
      target.dispatchEvent(
        new PointerEvent('pointercancel', { bubbles: true, pointerId: 1, pointerType: 'touch' }),
      )
    }

    await swipe(wrapper, -120, { midway: cancel })
    expect(router.currentRoute.value.name).toBe('training-status-planning')

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-load')
  })

  it('does not change tab under a row the finger lifted', async () => {
    const { wrapper, router } = await shell('/training-status/planning')
    const lift = (target: Element) => target.setAttribute('data-lifted', '')

    await swipe(wrapper, -120, { on: 'row', midway: lift })
    expect(router.currentRoute.value.name).toBe('training-status-planning')

    wrapper.find('[data-test="row"]').element.removeAttribute('data-lifted')
    await swipe(wrapper, -120, { on: 'row' })
    expect(router.currentRoute.value.name).toBe('training-status-load')
  })
})

describe('the band of pages under the finger', () => {
  it('draws the tab the finger heads for beside the page, either way, and keeps both once back at rest', async () => {
    const { wrapper, router, replace } = await shell('/training-status/planning')
    expect(drawn()).toEqual(['training-status-planning'])
    expect(shift()).toBe('')

    const f = finger(wrapper)
    await f.move(-5)
    expect(shift()).toBe('')
    expect(besides()).toEqual([])
    await f.move(-40)
    expect(shift()).toBe('translateX(-40px)')
    expect(besides()).toEqual(['training-status-load'])
    expect(drawn()).toEqual(['training-status-planning', 'training-status-load'])
    await f.move(30)
    expect(shift()).toBe('translateX(30px)')
    // The tab the finger left stays drawn: turning back draws nothing twice.
    expect(besides()).toEqual(['training-status-week', 'training-status-load'])
    await f.move(-40)
    expect(mounts).toEqual({
      'training-status-week': 1,
      'training-status-planning': 1,
      'training-status-load': 1,
    })

    await f.up(30)
    expect(shift()).toBe('translateX(0px)')
    await land()
    expect(shift()).toBe('')
    expect(shown()).toEqual(['training-status-planning'])
    expect(drawn()).toHaveLength(3)
    expect(router.currentRoute.value.name).toBe('training-status-planning')
    expect(replace).not.toHaveBeenCalled()
  })

  it.each([
    [-120, 'training-status-load', 'translateX(-100%)'],
    [120, 'training-status-week', 'translateX(100%)'],
  ])(
    'after a swipe of %i, slides the tab into place and only then opens it',
    async (dx, name, landed) => {
      const { wrapper, router, replace, push } = await shell('/training-status/planning')

      const f = finger(wrapper)
      await f.move(dx / 2)
      await f.up(dx)
      expect(shift()).toBe(landed)
      expect(besides()).toEqual([name])
      expect(replace).not.toHaveBeenCalled()

      // A transition of something inside the page, or of another property, is not the band's slide.
      await land('transform', wrapper.find('[data-test="plain"]').element)
      await land('opacity')
      expect(replace).not.toHaveBeenCalled()
      expect(router.currentRoute.value.name).toBe('training-status-planning')

      await land()
      expect(replace).toHaveBeenCalledTimes(1)
      expect(replace).toHaveBeenCalledWith({ name })
      expect(push).not.toHaveBeenCalled()
      expect(router.currentRoute.value.name).toBe(name)
      expect(shown()).toEqual([name])
      expect(shift()).toBe('')

      await land()
      expect(replace).toHaveBeenCalledTimes(1)
    },
  )

  it('ends the slide at once under a finger that goes down while the band still slides, and swipes on from the tab it reached', async () => {
    const { wrapper, router, replace, push } = await shell('/training-status/planning')

    const f = finger(wrapper)
    await f.move(-60)
    await f.up(-120)
    expect(shift()).toBe('translateX(-100%)')

    const g = finger(wrapper)
    await flushPromises()
    // The slide is over: the band rests on the load, opened at once.
    expect(shift()).toBe('')
    expect(shown()).toEqual(['training-status-load'])
    expect(router.currentRoute.value.name).toBe('training-status-load')
    expect(replace).toHaveBeenCalledTimes(1)
    await g.move(-60)
    // The tab beside the load, not beside the week.
    expect(shift()).toBe('translateX(-60px)')
    expect(besides()).toEqual(['training-status-planning', 'training-status-predictions'])
    await g.up(-120)
    await land()

    expect(router.currentRoute.value.name).toBe('training-status-predictions')
    expect(replace.mock.calls).toEqual([
      [{ name: 'training-status-load' }],
      [{ name: 'training-status-predictions' }],
    ])
    expect(push).not.toHaveBeenCalled()
    expect(mounts['training-status-load']).toBe(1)
  })

  it('puts the band back at once under a finger that goes down while it still comes back, and swipes from there', async () => {
    const { wrapper, router, replace } = await shell('/training-status/planning')

    const f = finger(wrapper)
    await f.move(-40)
    await f.up(-40)
    expect(shift()).toBe('translateX(0px)')

    const g = finger(wrapper)
    await nextTick()
    expect(shift()).toBe('')
    await g.move(-60)
    expect(shift()).toBe('translateX(-60px)')
    await g.up(-120)
    await land()
    expect(router.currentRoute.value.name).toBe('training-status-load')
    expect(replace).toHaveBeenCalledTimes(1)
  })

  it('swipes on while the router still opens the tab before, and never brings the band back', async () => {
    let holding = false
    const releases: (() => void)[] = []
    const hold = (r: Router) => {
      r.beforeEach(() =>
        holding ? new Promise<boolean>((resolve) => releases.push(() => resolve(true))) : true,
      )
    }
    const { wrapper, router, replace, push } = await shell('/training-status/planning', {}, hold)
    await settle()
    holding = true

    const f = finger(wrapper)
    await f.move(-60)
    await f.up(-120)
    const g = finger(wrapper)
    await flushPromises()
    // On the load already, its address still on its way.
    expect(shift()).toBe('')
    expect(shown()).toEqual(['training-status-load'])
    expect(router.currentRoute.value.name).toBe('training-status-planning')
    await g.move(-60)
    expect(shift()).toBe('translateX(-60px)')
    expect(besides()).toEqual(['training-status-planning', 'training-status-predictions'])
    await g.up(-120)
    await land()
    expect(shown()).toEqual(['training-status-predictions'])

    // The address of the load gives way to the newer one.
    releases[0]!()
    await flushPromises()
    expect(shown()).toEqual(['training-status-predictions'])
    expect(shift()).toBe('')
    releases[1]!()
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('training-status-predictions')
    expect(shown()).toEqual(['training-status-predictions'])
    expect(mounts['training-status-predictions']).toBe(1)
    expect(replace.mock.calls).toEqual([
      [{ name: 'training-status-load' }],
      [{ name: 'training-status-predictions' }],
    ])
    expect(push).not.toHaveBeenCalled()
  })

  it('puts the band back on the tab the router stays on, when it refuses the one slid to', async () => {
    const refuse = (r: Router) => {
      r.beforeEach((to) => to.name !== 'training-status-load')
    }
    const { wrapper, router } = await shell('/training-status/planning', {}, refuse)

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-planning')
    expect(shown()).toEqual(['training-status-planning'])
    expect(shift()).toBe('')
  })

  it('ends the slide under a finger on a chart of the tab sliding in, and leaves the chart to it', async () => {
    const { wrapper, router, replace } = await shell('/training-status/planning')
    await settle()
    const f = finger(wrapper)
    await f.move(-60)
    await f.up(-120)
    expect(shift()).toBe('translateX(-100%)')

    const chart = document.querySelector('[data-page="training-status-load"] [data-test="chart"]')!
    // Where a browser sends the finger: an `inert` subtree is never hit, its first ancestor out of it is.
    const target = chart.closest('[inert]')?.parentElement ?? chart
    const at = (type: string, x: number) => {
      const init = { bubbles: true, pointerId: 2, isPrimary: true, pointerType: 'touch' }
      target.dispatchEvent(new PointerEvent(type, { ...init, clientX: x, clientY: 300 }))
    }
    at('pointerdown', 500)
    touch(target, 'touchstart', 1)
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('training-status-load')
    at('pointermove', 440)
    await nextTick()
    at('pointerup', 380)
    touch(target, 'touchend', 0)
    await flushPromises()
    await land()

    expect(router.currentRoute.value.name).toBe('training-status-load')
    expect(replace).toHaveBeenCalledTimes(1)
  })

  it('takes a finger that goes down after a slide whose end never came', async () => {
    const { wrapper, router, replace, push } = await shell('/training-status/planning')

    const f = finger(wrapper)
    await f.move(-60)
    await f.up(-120)
    expect(shift()).toBe('translateX(-100%)')

    // No `transitionend` nor `transitioncancel`, ever.
    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-predictions')
    expect(replace).toHaveBeenCalledTimes(2)
    expect(push).not.toHaveBeenCalled()
  })

  it('drops the slide when a tab is opened by its link meanwhile', async () => {
    const { wrapper, router, replace } = await shell('/training-status/planning')

    const f = finger(wrapper)
    await f.move(-60)
    await f.up(-120)
    await router.push({ name: 'training-status-fitness' })
    await flushPromises()
    expect(drawn()).toEqual(['training-status-fitness'])
    expect(shift()).toBe('')

    await land()
    expect(replace).not.toHaveBeenCalled()
    expect(router.currentRoute.value.name).toBe('training-status-fitness')
  })

  it('with reduced motion, opens the tab as the finger lets go, and drops a short one at once', async () => {
    reducedMotion = true
    const { wrapper, router, replace } = await shell('/training-status/planning')

    const f = finger(wrapper)
    await f.move(-40)
    expect(besides()).toEqual(['training-status-load'])
    await f.up(-40)
    expect(shift()).toBe('')
    expect(shown()).toEqual(['training-status-planning'])
    expect(replace).not.toHaveBeenCalled()

    const g = finger(wrapper)
    await g.move(-60)
    expect(besides()).toEqual(['training-status-load'])
    await g.up(-120)
    expect(replace).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.name).toBe('training-status-load')
    expect(shown()).toEqual(['training-status-load'])
    expect(shift()).toBe('')
  })

  it('moves the page alone toward a tab whose page is not loaded yet, then draws it once loaded', async () => {
    let loaded!: (component: unknown) => void
    const loading = new Promise((resolve) => {
      loaded = resolve
    })
    const { wrapper, router, replace } = await shell('/training-status/planning', {
      'training-status-load': () => loading,
    })

    const f = finger(wrapper)
    await f.move(-40)
    expect(shift()).toBe('translateX(-40px)')
    expect(drawn()).toEqual(['training-status-planning'])
    await f.up(-40)
    await land()
    expect(shift()).toBe('')

    // Let go past the threshold, the tab is asked for at once: no slide is drawn to wait for.
    const g = finger(wrapper)
    await g.move(-60)
    await g.up(-120)
    expect(replace).toHaveBeenCalledTimes(1)
    expect(replace).toHaveBeenCalledWith({ name: 'training-status-load' })

    loaded(page('training-status-load'))
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('training-status-load')
    expect(shown()).toEqual(['training-status-load'])
    expect(shift()).toBe('')

    await swipe(wrapper, 120)
    expect(router.currentRoute.value.name).toBe('training-status-planning')
    const k = finger(wrapper)
    await k.move(-40)
    expect(besides()).toEqual(['training-status-load'])
    await k.up(-40)
  })

  it.each([
    ['scrolled down the page', -500, null, '500px'],
    ['at the top of the page, under the band', 200, null, '0px'],
    ['scrolled down under the pinned bar', -500, 56, '556px'],
  ])(
    'shows the top of the tab beside at the top of the screen, %s',
    async (_when, top, bar, expected) => {
      if (bar !== null) {
        const header = document.createElement('header')
        header.dataset.test = 'bar'
        header.style.position = 'sticky'
        const pinned = { top: 0, bottom: bar } as DOMRect
        vi.spyOn(header, 'getBoundingClientRect').mockReturnValue(pinned)
        document.body.prepend(header)
      }
      const { wrapper } = await shell('/training-status/planning')
      const scrolled = { top, bottom: top + 900 } as DOMRect
      vi.spyOn(band() as HTMLElement, 'getBoundingClientRect').mockReturnValue(scrolled)

      const f = finger(wrapper)
      await f.move(-40)
      const peer = document.querySelector<HTMLElement>('[data-testid="tab-peer"]')
      expect(peer?.style.top).toBe(expected)
      await f.up(-40)
    },
  )

  it.each([
    ['to the right of the first tab', '/training-status/overview', 120, 2],
    ['to the left of the last tab', '/training-status/fitness', -120, 2],
    ['on a page without a tab', '/training-status/session', -120, 1],
  ])('stays put %s', async (_where, path, dx, pages) => {
    const { wrapper } = await shell(path)
    await settle()
    expect(drawn()).toHaveLength(pages)

    await swipe(wrapper, dx, {
      midway: () => {
        expect(shift()).toBe('')
        expect(drawn()).toHaveLength(pages)
      },
    })
    expect(shift()).toBe('')
    expect(drawn()).toHaveLength(pages)
  })

  it.each([
    ['a text box', 'text-box'],
    ['a chart with a cursor', 'chart'],
  ])('stays put under a drag that starts in %s', async (_what, on) => {
    const { wrapper } = await shell('/training-status/planning')

    await swipe(wrapper, -120, {
      on,
      midway: () => {
        expect(shift()).toBe('')
        expect(besides()).toEqual([])
      },
    })
  })

  it('goes back once another finger goes down, and when the browser takes the finger', async () => {
    const { wrapper, router } = await shell('/training-status/planning')
    const f = finger(wrapper)
    await f.move(-40)
    expect(shift()).toBe('translateX(-40px)')

    const init = { bubbles: true, pointerId: 2, isPrimary: false, pointerType: 'touch' }
    document.body.dispatchEvent(new PointerEvent('pointerdown', init))
    await f.move(-60)
    expect(shift()).toBe('translateX(0px)')
    await f.up(-60)
    await land()
    expect(shift()).toBe('')
    expect(shown()).toEqual(['training-status-planning'])

    const g = finger(wrapper)
    await g.move(-40)
    expect(besides()).toEqual(['training-status-load'])
    g.target.dispatchEvent(
      new PointerEvent('pointercancel', { bubbles: true, pointerId: 1, pointerType: 'touch' }),
    )
    await nextTick()
    expect(shift()).toBe('translateX(0px)')
    await land()
    expect(shift()).toBe('')
    expect(shown()).toEqual(['training-status-planning'])
    expect(router.currentRoute.value.name).toBe('training-status-planning')
  })

  it('goes back under a row the finger lifts', async () => {
    const { wrapper } = await shell('/training-status/planning')
    const f = finger(wrapper, { on: 'row' })
    await f.move(-40)
    expect(shift()).toBe('translateX(-40px)')

    f.target.setAttribute('data-lifted', '')
    await f.move(-80)
    expect(shift()).toBe('translateX(0px)')
    await f.up(-80)
    await land()
    expect(shift()).toBe('')
    expect(shown()).toEqual(['training-status-planning'])
  })
})

describe('the week drawn beside', () => {
  const s = {
    week: { start: '2026-11-30', done_days: [] },
    ahead: { next: null, outline: [] },
  } as unknown as Suggestion
  const WEEK = {
    components: { WeekPager },
    setup: () => ({ s }),
    template: `<div data-page="training-status-week">
      <WeekPager :suggestion="s"><p data-test="this-week">this week</p></WeekPager>
    </div>`,
  }

  it('reads its own address, and writes nothing in the address of the tab beside it', async () => {
    // An address the week would clear, were it the week's.
    const { wrapper, router, replace, push } = await shell('/training-status/planning?week=nope', {
      'training-status-week': WEEK,
    })

    const f = finger(wrapper)
    await f.move(40)
    await flushPromises()
    expect(besides()).toEqual(['training-status-week'])
    const shown = document.querySelector('[data-testid="tab-peer"] [data-test="this-week"]')
    expect(shown).not.toBeNull()
    expect(replace).not.toHaveBeenCalled()
    await f.up(40)
    await land()

    expect(replace).not.toHaveBeenCalled()
    expect(push).not.toHaveBeenCalled()
    expect(router.currentRoute.value.fullPath).toBe('/training-status/planning?week=nope')
  })
})

describe('the tabs drawn beside, ahead of the finger', () => {
  const ALL_ONCE = {
    'training-status-week': 1,
    'training-status-planning': 1,
    'training-status-load': 1,
  }

  it('draws the tab alone, then the tabs either side one at a time once the browser is idle', async () => {
    await shell('/training-status/planning')
    expect(drawn()).toEqual(['training-status-planning'])
    // Positioned from the start: the tabs drawn later change nothing of the page's layout.
    expect(band()?.classList.contains('relative')).toBe(true)
    // At most 500 ms, should the browser never be idle.
    expect(asked()).toEqual([500])

    await whenIdle()
    expect(drawn()).toHaveLength(2)
    expect(asked()).toEqual([500])
    await whenIdle()
    expect(drawn()).toEqual([
      'training-status-week',
      'training-status-planning',
      'training-status-load',
    ])
    expect(asked()).toEqual([])
    expect(mounts).toEqual(ALL_ONCE)
  })

  it('without idle callbacks, draws the tabs either side within 500 ms each', async () => {
    vi.stubGlobal('requestIdleCallback', undefined)
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    await shell('/training-status/planning')
    expect(drawn()).toEqual(['training-status-planning'])

    await vi.advanceTimersByTimeAsync(500)
    await flushPromises()
    expect(drawn()).toHaveLength(2)
    await vi.advanceTimersByTimeAsync(500)
    await flushPromises()
    expect(drawn()).toHaveLength(3)
  })

  it('opens a tab by its link alone, and draws the tabs either side after it', async () => {
    const { wrapper, router } = await shell('/training-status/planning')
    await settle()

    await wrapper.find('a[href="/training-status/fitness"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('training-status-fitness')
    expect(drawn()).toEqual(['training-status-fitness'])
    expect(asked()).toEqual([500])

    await settle()
    expect(drawn()).toEqual(['training-status-predictions', 'training-status-fitness'])
    expect(mounts['training-status-fitness']).toBe(1)
    expect(mounts['training-status-predictions']).toBe(1)
  })

  it('mounts no page between the finger going down and lifting, the tabs either side drawn before', async () => {
    const { wrapper } = await shell('/training-status/planning')
    await settle()
    expect(mounts).toEqual(ALL_ONCE)

    const f = finger(wrapper)
    await f.move(-40)
    await f.move(30)
    await f.move(-60)
    expect(mounts).toEqual(ALL_ONCE)
    await f.up(-120)
    expect(mounts).toEqual(ALL_ONCE)
  })

  it('draws no tab ahead while a finger is down or the band moves, past the deadline, and draws it at rest', async () => {
    const { wrapper } = await shell('/training-status/planning')

    const f = finger(wrapper)
    // The deadline passes with the finger down.
    await whenIdle()
    expect(drawn()).toEqual(['training-status-planning'])
    // The tab the finger heads for is drawn at once, as the finger gets there first.
    await f.move(-40)
    expect(drawn()).toEqual(['training-status-planning', 'training-status-load'])
    await whenIdle()
    expect(drawn()).toEqual(['training-status-planning', 'training-status-load'])
    await f.up(-40)
    expect(shift()).toBe('translateX(0px)')
    await whenIdle()
    expect(drawn()).toEqual(['training-status-planning', 'training-status-load'])

    await land()
    await settle()
    expect(drawn()).toEqual([
      'training-status-week',
      'training-status-planning',
      'training-status-load',
    ])
    expect(mounts).toEqual(ALL_ONCE)
  })

  it('mounts nothing ahead under a finger the browser took to scroll, until it lifts', async () => {
    const { wrapper } = await shell('/training-status/planning')

    const f = finger(wrapper)
    f.target.dispatchEvent(
      new PointerEvent('pointercancel', { bubbles: true, pointerId: 1, pointerType: 'touch' }),
    )
    await nextTick()
    await whenIdle()
    expect(drawn()).toEqual(['training-status-planning'])

    await f.up(0)
    await settle()
    expect(drawn()).toHaveLength(3)
  })

  it.each([
    ['a chart with a cursor', 'chart'],
    ['a text box', 'text-box'],
  ])('mounts nothing ahead under a finger down on %s, until it lifts', async (_what, on) => {
    const { wrapper } = await shell('/training-status/planning')

    const f = finger(wrapper, { on })
    await whenIdle()
    expect(drawn()).toEqual(['training-status-planning'])

    await f.up(0)
    await settle()
    expect(drawn()).toHaveLength(3)
  })

  it('hides the tabs drawn beside at rest, and shows the one the finger heads for', async () => {
    const { wrapper } = await shell('/training-status/planning')
    await settle()
    const hidden = () =>
      Object.fromEntries(
        [...document.querySelectorAll('[data-testid="tab-peer"]')].map((el) => [
          el.querySelector('[data-page]')?.getAttribute('data-page'),
          el.classList.contains('invisible'),
        ]),
      )

    expect(hidden()).toEqual({ 'training-status-week': true, 'training-status-load': true })
    const f = finger(wrapper)
    await f.move(-40)
    expect(hidden()).toEqual({ 'training-status-week': true, 'training-status-load': false })
    await f.up(-120)
    expect(hidden()).toEqual({ 'training-status-week': true, 'training-status-load': false })
    await land()
    await settle()
    expect(hidden()).toEqual({
      'training-status-planning': true,
      'training-status-predictions': true,
    })
  })

  it('keeps the tabs drawn beside inert and hidden, and the tab shown within reach', async () => {
    const { wrapper } = await shell('/training-status/planning')
    await settle()
    const reach = () =>
      Object.fromEntries(
        [...document.querySelectorAll('[data-page]')].map((el) => [
          el.getAttribute('data-page'),
          {
            inert: el.closest('[inert]') !== null,
            hidden: el.closest('[aria-hidden="true"]') !== null,
          },
        ]),
      )
    const out = { inert: true, hidden: true }
    const within = { inert: false, hidden: false }

    expect(reach()).toEqual({
      'training-status-week': out,
      'training-status-planning': within,
      'training-status-load': out,
    })

    await swipe(wrapper, -120)
    await settle()
    expect(reach()).toEqual({
      'training-status-planning': out,
      'training-status-load': within,
      'training-status-predictions': out,
    })
  })
})

describe('the tab beside that becomes the tab', () => {
  it('after a whole swipe, is the page the finger slid in, each tab mounted once', async () => {
    const { wrapper, router } = await shell('/training-status/planning')
    await settle()

    const f = finger(wrapper)
    await f.move(-60)
    const slid = document.querySelector('[data-page="training-status-load"]')
    await f.up(-120)
    await land()
    expect(router.currentRoute.value.name).toBe('training-status-load')
    await settle()

    expect(mounts).toEqual({
      'training-status-week': 1,
      'training-status-planning': 1,
      'training-status-load': 1,
      'training-status-predictions': 1,
    })
    expect(document.querySelector('[data-page="training-status-load"]') === slid).toBe(true)
  })

  it('after a tap on its link, is the page drawn beside, each tab mounted once', async () => {
    const { wrapper, router } = await shell('/training-status/planning')
    await settle()
    expect(mounts['training-status-load']).toBe(1)
    const beside = document.querySelector('[data-page="training-status-load"]')

    await wrapper.find('a[href="/training-status/load"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('training-status-load')

    expect(mounts).toEqual({
      'training-status-week': 1,
      'training-status-planning': 1,
      'training-status-load': 1,
    })
    expect(document.querySelector('[data-page="training-status-load"]') === beside).toBe(true)
  })
})

/**
 * A page that reads its data once mounted, and notes each read in `log`.
 * @param staleTime How long what it read stays fresh.
 * @param answer What the read resolves to.
 */
function reading(name: string, log: string[], staleTime = 60_000, answer = async () => name) {
  return {
    setup() {
      useQuery({
        queryKey: ['reading', name],
        queryFn: () => {
          log.push(`read ${name}`)
          return answer()
        },
        staleTime,
      })
    },
    template: `<div data-page="${name}"><p data-test="plain">a card</p></div>`,
  }
}

/** Opens the load, beside the week, by a swipe or by a tap on its link. */
async function open(how: string, wrapper: Mounted) {
  if (how === 'swipe') return swipe(wrapper, -120)
  await wrapper.find('a[href="/training-status/load"]').trigger('click')
  await flushPromises()
}

describe('the tab kept beside, once open', () => {
  async function keptBeside(log: string[]) {
    const load = reading('training-status-load', log)
    // As the app hooks the reset of what the page read, before it is mounted.
    const hook = (r: Router) => {
      r.afterEach(() => {
        log.push('address')
      })
    }
    const pages = { 'training-status-load': load }
    const { wrapper, router } = await shell('/training-status/planning', pages, hook)
    router.afterEach(() => {
      log.push('address, hooked once mounted')
    })
    await settle()
    expect(log).toEqual(['address', 'read training-status-load'])
    log.splice(0)
    return { wrapper, router }
  }

  it.each(['swipe', 'tap'])(
    'after a %s, reads again what went stale while it waited, once the address has changed',
    async (how) => {
      // Each reader learns its data went stale from a timer of its own.
      vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] })
      const log: string[] = []
      const { wrapper, router } = await keptBeside(log)
      await vi.advanceTimersByTimeAsync(61_000)

      await open(how, wrapper)
      expect(router.currentRoute.value.name).toBe('training-status-load')
      expect(log).toEqual(['address', 'address, hooked once mounted', 'read training-status-load'])
    },
  )

  it.each(['swipe', 'tap'])('after a %s, reads nothing again while it is fresh', async (how) => {
    const log: string[] = []
    const { wrapper, router } = await keptBeside(log)

    await open(how, wrapper)
    expect(router.currentRoute.value.name).toBe('training-status-load')
    expect(log).toEqual(['address', 'address, hooked once mounted'])
  })
})

describe('the tab opened, once its read is under way or from further away', () => {
  it.each(['swipe', 'tap'])('after a %s, leaves a read again still running alone', async (how) => {
    const log: string[] = []
    // The first read answers; the next one, under way as the tab opens, does not yet.
    let reads = 0
    const answer = () => (++reads === 1 ? Promise.resolve('read') : new Promise<string>(() => {}))
    const pages = { 'training-status-load': reading('training-status-load', log, 0, answer) }
    const { wrapper, router, queryClient } = await shell('/training-status/planning', pages)
    await settle()
    void queryClient.refetchQueries({ queryKey: ['reading', 'training-status-load'] })
    await flushPromises()
    expect(log).toEqual(['read training-status-load', 'read training-status-load'])
    log.splice(0)

    await open(how, wrapper)
    expect(router.currentRoute.value.name).toBe('training-status-load')
    expect(log).toEqual([])
  })

  it('opened by its link from further away, reads only its own data, once', async () => {
    const log: string[] = []
    const now = async () => 'read'
    const pages = {
      // Stale at once, and still shown as the link is tapped.
      'training-status-planning': reading('training-status-planning', log, 0, now),
      'training-status-fitness': reading('training-status-fitness', log, 60_000, now),
    }
    const { wrapper, router } = await shell('/training-status/planning', pages)
    await settle()
    expect(log).toEqual(['read training-status-planning'])
    log.splice(0)

    await wrapper.find('a[href="/training-status/fitness"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('training-status-fitness')
    expect(log).toEqual(['read training-status-fitness'])
  })
})
