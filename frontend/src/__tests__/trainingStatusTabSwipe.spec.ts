import { afterEach, describe, expect, it, vi } from 'vitest'
import { h, nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter, RouterView, type RouteRecordRaw } from 'vue-router'

import i18n from '@/i18n'
import appRouter from '@/router'
import TrainingStatusView from '@/features/trainingStatus/views/TrainingStatusView.vue'

// Every page shows the same places a finger may start from.
const PAGE = {
  template: `<div>
    <p data-test="plain">a card</p>
    <input data-test="text-box" />
    <textarea data-test="text-area"></textarea>
    <select data-test="list"><option>1</option></select>
    <div data-test="editable" contenteditable="true"><span>draft</span></div>
    <div data-swipe="chart"><svg data-test="chart"></svg></div>
    <ol><li data-test="row">a session</li></ol>
  </div>`,
}

// The module's routes as the app declares them, each page on the stub and each redirect kept.
const moduleRoute = appRouter.options.routes.find((r) => r.path === '/training-status')
function stubbed(child: RouteRecordRaw): RouteRecordRaw {
  if (child.redirect) return { path: child.path, name: child.name, redirect: child.redirect }
  return { path: child.path, name: child.name, component: PAGE }
}

type Mounted = ReturnType<typeof mount>
const mounted: Mounted[] = []

afterEach(() => {
  mounted.splice(0).forEach((w) => w.unmount())
})

async function shell(path: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/training-status',
        component: TrainingStatusView,
        children: (moduleRoute?.children ?? []).map(stubbed),
      },
    ],
  })
  await router.push(path)
  const wrapper = mount(
    { render: () => h(RouterView) },
    { global: { plugins: [i18n, router, createPinia()] }, attachTo: document.body },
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

async function swipe(w: Mounted, dx: number, stroke: Stroke = {}) {
  const f = finger(w, stroke)
  await f.move(dx / 2)
  await stroke.midway?.(f.target)
  await f.up(dx)
}

/** Where the page of the tab is drawn, as far as the finger moved it. */
function shift(w: Mounted) {
  return (w.find('[data-testid="tab-page"]').element as HTMLElement).style.transform
}

const frame = () => new Promise((resolve) => requestAnimationFrame(resolve))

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

describe('the page under the finger', () => {
  it('follows a finger across it, and comes back when the finger lets go short of a swipe', async () => {
    const { wrapper, router } = await shell('/training-status/week')

    const f = finger(wrapper)
    await f.move(-5)
    expect(shift(wrapper)).toBe('')
    await f.move(-40)
    expect(shift(wrapper)).toBe('translateX(-40px)')
    await f.move(30)
    expect(shift(wrapper)).toBe('translateX(30px)')
    await f.up(30)

    expect(router.currentRoute.value.name).toBe('training-status-week')
    expect(shift(wrapper)).toBe('')
  })

  it.each([
    [-120, 'training-status-load', 'translateX(100%)'],
    [120, 'training-status-overview', 'translateX(-100%)'],
  ])(
    'after a swipe of %i, brings the tab in from the side the finger left',
    async (dx, name, from) => {
      const { wrapper, router } = await shell('/training-status/week')

      await swipe(wrapper, dx)

      expect(router.currentRoute.value.name).toBe(name)
      expect(shift(wrapper)).toBe(from)
      await frame()
      await frame()
      await nextTick()
      expect(shift(wrapper)).toBe('')
    },
  )

  it.each([
    ['to the right of the first tab', '/training-status/overview', 120],
    ['to the left of the last tab', '/training-status/fitness', -120],
    ['on a page without a tab', '/training-status/session', -120],
  ])('stays put %s', async (_where, path, dx) => {
    const { wrapper } = await shell(path)

    await swipe(wrapper, dx, { midway: () => expect(shift(wrapper)).toBe('') })
    expect(shift(wrapper)).toBe('')
  })

  it.each([
    ['a text box', 'text-box'],
    ['a chart with a cursor', 'chart'],
  ])('stays put under a drag that starts in %s', async (_what, on) => {
    const { wrapper } = await shell('/training-status/week')

    await swipe(wrapper, -120, { on, midway: () => expect(shift(wrapper)).toBe('') })
  })

  it('stays put once another finger goes down, and when the browser takes the finger', async () => {
    const { wrapper } = await shell('/training-status/week')
    const f = finger(wrapper)
    await f.move(-40)
    expect(shift(wrapper)).toBe('translateX(-40px)')

    const init = { bubbles: true, pointerId: 2, isPrimary: false, pointerType: 'touch' }
    document.body.dispatchEvent(new PointerEvent('pointerdown', init))
    await f.move(-60)
    expect(shift(wrapper)).toBe('')
    await f.up(-60)

    const g = finger(wrapper)
    await g.move(-40)
    g.target.dispatchEvent(
      new PointerEvent('pointercancel', { bubbles: true, pointerId: 1, pointerType: 'touch' }),
    )
    await nextTick()
    expect(shift(wrapper)).toBe('')
  })

  it('lets go of the page under a row the finger lifts', async () => {
    const { wrapper } = await shell('/training-status/week')
    const f = finger(wrapper, { on: 'row' })
    await f.move(-40)
    expect(shift(wrapper)).toBe('translateX(-40px)')

    f.target.setAttribute('data-lifted', '')
    await f.move(-80)
    expect(shift(wrapper)).toBe('')
    await f.up(-80)
  })
})
