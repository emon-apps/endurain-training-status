import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { h, nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createMemoryHistory, createRouter, RouterView, type RouteRecordRaw } from 'vue-router'

import type { Suggestion } from '@/features/trainingStatus/types'

import i18n from '@/i18n'
import appRouter from '@/router'
import WeekPager from '@/features/trainingStatus/components/WeekPager.vue'
import TrainingStatusView from '@/features/trainingStatus/views/TrainingStatusView.vue'

// Every page shows the same places a finger may start from, under the name of its route.
function page(name: string) {
  return {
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

// jsdom has no `matchMedia`; the app asks it whether motion is reduced.
let reducedMotion = false
beforeEach(() => {
  reducedMotion = false
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: query === '(prefers-reduced-motion: reduce)' && reducedMotion,
    media: query,
  }))
})

afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  document.querySelectorAll('header[data-test="bar"]').forEach((bar) => bar.remove())
})

async function shell(path: string, pages: Record<string, unknown> = {}) {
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
  return { wrapper, router, replace, push }
}

interface Stroke {
  pointerType?: string
  /** Where the finger goes down: the `data-test` of an element of the page. */
  on?: string
  /** Run with the finger halfway, before it comes up. */
  midway?: (target: Element) => void | Promise<void>
}

/** A finger down mid-screen, moved and lifted `dx` pixels across from there; jsdom is 1024 pixels wide. */
function finger(w: Mounted, stroke: Stroke = {}) {
  const { pointerType = 'touch', on = 'plain' } = stroke
  const found = w.find(`[data-test="${on}"]`).element
  const target = found.firstElementChild ?? found
  function at(type: string, x: number) {
    const init = { bubbles: true, pointerId: 1, isPrimary: true, pointerType }
    target.dispatchEvent(new PointerEvent(type, { ...init, clientX: x, clientY: 300 }))
  }
  at('pointerdown', 500)
  return {
    target,
    async move(dx: number) {
      at('pointermove', 500 + dx)
      await nextTick()
    },
    async up(dx: number) {
      at('pointerup', 500 + dx)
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

/** The page drawn beside the page of the tab, if any. */
function beside() {
  const peer = document.querySelector('[data-testid="tab-peer"] [data-page]')
  return peer?.getAttribute('data-page') ?? null
}

describe('swiping the tabs', () => {
  it('opens the next tab to the left and the previous one to the right, in place of the page', async () => {
    const { wrapper, router, replace, push } = await shell('/training-status/week')

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-load')
    await swipe(wrapper, 120)
    await swipe(wrapper, 120)
    expect(router.currentRoute.value.name).toBe('training-status-overview')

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
  })

  it.each([
    ['a text box', 'text-box'],
    ['a text area', 'text-area'],
    ['a list', 'list'],
    ['an editable block', 'editable'],
    ['a chart with a cursor', 'chart'],
  ])('leaves a drag that starts in %s to it', async (_what, on) => {
    const { wrapper, router } = await shell('/training-status/week')

    await swipe(wrapper, -120, { on })
    expect(router.currentRoute.value.name).toBe('training-status-week')

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-load')
  })

  it.each(['mouse', 'pen'])('leaves a %s drag to text selection', async (pointerType) => {
    const { wrapper, router } = await shell('/training-status/week')

    await swipe(wrapper, -120, { pointerType })
    expect(router.currentRoute.value.name).toBe('training-status-week')

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-load')
  })

  it('does not change tab when another finger goes down outside the page meanwhile', async () => {
    const { wrapper, router } = await shell('/training-status/week')
    const second = () => {
      const init = { bubbles: true, pointerId: 2, isPrimary: false, pointerType: 'touch' }
      document.body.dispatchEvent(new PointerEvent('pointerdown', init))
      document.body.dispatchEvent(new PointerEvent('pointerup', init))
    }

    await swipe(wrapper, -120, { midway: second })
    expect(router.currentRoute.value.name).toBe('training-status-week')

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-load')
  })

  it('stops watching for other fingers when the trace ends and when the page leaves', async () => {
    const { wrapper } = await shell('/training-status/week')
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
    const { wrapper, router } = await shell('/training-status/week')
    const cancel = (target: Element) => {
      target.dispatchEvent(
        new PointerEvent('pointercancel', { bubbles: true, pointerId: 1, pointerType: 'touch' }),
      )
    }

    await swipe(wrapper, -120, { midway: cancel })
    expect(router.currentRoute.value.name).toBe('training-status-week')

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-load')
  })

  it('does not change tab under a row the finger lifted', async () => {
    const { wrapper, router } = await shell('/training-status/week')
    const lift = (target: Element) => target.setAttribute('data-lifted', '')

    await swipe(wrapper, -120, { on: 'row', midway: lift })
    expect(router.currentRoute.value.name).toBe('training-status-week')

    wrapper.find('[data-test="row"]').element.removeAttribute('data-lifted')
    await swipe(wrapper, -120, { on: 'row' })
    expect(router.currentRoute.value.name).toBe('training-status-load')
  })
})

describe('the band of pages under the finger', () => {
  it('draws the tab the finger heads for beside the page, and only the page once back at rest', async () => {
    const { wrapper, router, replace } = await shell('/training-status/week')
    expect(drawn()).toEqual(['training-status-week'])
    expect(shift()).toBe('')

    const f = finger(wrapper)
    await f.move(-5)
    expect(shift()).toBe('')
    expect(beside()).toBeNull()
    await f.move(-40)
    expect(shift()).toBe('translateX(-40px)')
    expect(beside()).toBe('training-status-load')
    expect(drawn()).toEqual(['training-status-week', 'training-status-load'])
    await f.move(30)
    expect(shift()).toBe('translateX(30px)')
    expect(beside()).toBe('training-status-overview')
    expect(drawn()).toHaveLength(2)

    await f.up(30)
    expect(shift()).toBe('translateX(0px)')
    expect(beside()).toBe('training-status-overview')
    await land()
    expect(shift()).toBe('')
    expect(drawn()).toEqual(['training-status-week'])
    expect(router.currentRoute.value.name).toBe('training-status-week')
    expect(replace).not.toHaveBeenCalled()
  })

  it.each([
    [-120, 'training-status-load', 'translateX(-100%)'],
    [120, 'training-status-overview', 'translateX(100%)'],
  ])(
    'after a swipe of %i, slides the tab into place and only then opens it',
    async (dx, name, landed) => {
      const { wrapper, router, replace, push } = await shell('/training-status/week')

      const f = finger(wrapper)
      await f.move(dx / 2)
      await f.up(dx)
      expect(shift()).toBe(landed)
      expect(beside()).toBe(name)
      expect(replace).not.toHaveBeenCalled()

      // A transition of something inside the page, or of another property, is not the band's slide.
      await land('transform', wrapper.find('[data-test="plain"]').element)
      await land('opacity')
      expect(replace).not.toHaveBeenCalled()
      expect(router.currentRoute.value.name).toBe('training-status-week')

      await land()
      expect(replace).toHaveBeenCalledTimes(1)
      expect(replace).toHaveBeenCalledWith({ name })
      expect(push).not.toHaveBeenCalled()
      expect(router.currentRoute.value.name).toBe(name)
      expect(drawn()).toEqual([name])
      expect(shift()).toBe('')

      await land()
      expect(replace).toHaveBeenCalledTimes(1)
    },
  )

  it('ignores a finger that goes down while the band is still sliding, and takes the next one', async () => {
    const { wrapper, router, replace } = await shell('/training-status/week')

    const f = finger(wrapper)
    await f.move(-60)
    await f.up(-120)
    expect(shift()).toBe('translateX(-100%)')

    const g = finger(wrapper)
    await g.move(-60)
    expect(shift()).toBe('translateX(-100%)')
    expect(beside()).toBe('training-status-load')
    await g.up(-120)
    expect(shift()).toBe('translateX(-100%)')
    expect(replace).not.toHaveBeenCalled()

    await land()
    expect(router.currentRoute.value.name).toBe('training-status-load')
    expect(replace).toHaveBeenCalledTimes(1)

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-predictions')
    expect(replace).toHaveBeenCalledTimes(2)
  })

  it('ignores a finger that goes down while the band is still coming back', async () => {
    const { wrapper, router } = await shell('/training-status/week')

    const f = finger(wrapper)
    await f.move(-40)
    await f.up(-40)
    expect(shift()).toBe('translateX(0px)')

    const g = finger(wrapper)
    await g.move(-60)
    expect(shift()).toBe('translateX(0px)')
    await g.up(-120)
    await land()
    expect(router.currentRoute.value.name).toBe('training-status-week')
    expect(drawn()).toEqual(['training-status-week'])

    await swipe(wrapper, -120)
    expect(router.currentRoute.value.name).toBe('training-status-load')
  })

  it('drops the slide when a tab is opened by its link meanwhile', async () => {
    const { wrapper, router, replace } = await shell('/training-status/week')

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
    const { wrapper, router, replace } = await shell('/training-status/week')

    const f = finger(wrapper)
    await f.move(-40)
    expect(beside()).toBe('training-status-load')
    await f.up(-40)
    expect(shift()).toBe('')
    expect(drawn()).toEqual(['training-status-week'])

    const g = finger(wrapper)
    await g.move(-60)
    expect(beside()).toBe('training-status-load')
    await g.up(-120)
    expect(replace).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.name).toBe('training-status-load')
    expect(drawn()).toEqual(['training-status-load'])
    expect(shift()).toBe('')
  })

  it('moves the page alone toward a tab whose page is not loaded yet, then draws it once loaded', async () => {
    let loaded!: (component: unknown) => void
    const loading = new Promise((resolve) => {
      loaded = resolve
    })
    const { wrapper, router, replace } = await shell('/training-status/week', {
      'training-status-load': () => loading,
    })

    const f = finger(wrapper)
    await f.move(-40)
    expect(shift()).toBe('translateX(-40px)')
    expect(drawn()).toEqual(['training-status-week'])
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
    expect(drawn()).toEqual(['training-status-load'])
    expect(shift()).toBe('')

    await swipe(wrapper, 120)
    expect(router.currentRoute.value.name).toBe('training-status-week')
    const k = finger(wrapper)
    await k.move(-40)
    expect(beside()).toBe('training-status-load')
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
      const { wrapper } = await shell('/training-status/week')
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
    ['to the right of the first tab', '/training-status/overview', 120],
    ['to the left of the last tab', '/training-status/fitness', -120],
    ['on a page without a tab', '/training-status/session', -120],
  ])('stays put %s', async (_where, path, dx) => {
    const { wrapper } = await shell(path)

    await swipe(wrapper, dx, {
      midway: () => {
        expect(shift()).toBe('')
        expect(drawn()).toHaveLength(1)
      },
    })
    expect(shift()).toBe('')
    expect(drawn()).toHaveLength(1)
  })

  it.each([
    ['a text box', 'text-box'],
    ['a chart with a cursor', 'chart'],
  ])('stays put under a drag that starts in %s', async (_what, on) => {
    const { wrapper } = await shell('/training-status/week')

    await swipe(wrapper, -120, {
      on,
      midway: () => {
        expect(shift()).toBe('')
        expect(beside()).toBeNull()
      },
    })
  })

  it('goes back once another finger goes down, and when the browser takes the finger', async () => {
    const { wrapper, router } = await shell('/training-status/week')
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
    expect(drawn()).toEqual(['training-status-week'])

    const g = finger(wrapper)
    await g.move(-40)
    expect(beside()).toBe('training-status-load')
    g.target.dispatchEvent(
      new PointerEvent('pointercancel', { bubbles: true, pointerId: 1, pointerType: 'touch' }),
    )
    await nextTick()
    expect(shift()).toBe('translateX(0px)')
    await land()
    expect(shift()).toBe('')
    expect(drawn()).toEqual(['training-status-week'])
    expect(router.currentRoute.value.name).toBe('training-status-week')
  })

  it('goes back under a row the finger lifts', async () => {
    const { wrapper } = await shell('/training-status/week')
    const f = finger(wrapper, { on: 'row' })
    await f.move(-40)
    expect(shift()).toBe('translateX(-40px)')

    f.target.setAttribute('data-lifted', '')
    await f.move(-80)
    expect(shift()).toBe('translateX(0px)')
    await f.up(-80)
    await land()
    expect(shift()).toBe('')
    expect(drawn()).toEqual(['training-status-week'])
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
    const { wrapper, router, replace, push } = await shell('/training-status/load?week=nonsense', {
      'training-status-week': WEEK,
    })

    const f = finger(wrapper)
    await f.move(40)
    await flushPromises()
    expect(beside()).toBe('training-status-week')
    const shown = document.querySelector('[data-testid="tab-peer"] [data-test="this-week"]')
    expect(shown).not.toBeNull()
    expect(replace).not.toHaveBeenCalled()
    await f.up(40)
    await land()

    expect(replace).not.toHaveBeenCalled()
    expect(push).not.toHaveBeenCalled()
    expect(router.currentRoute.value.fullPath).toBe('/training-status/load?week=nonsense')
  })
})
