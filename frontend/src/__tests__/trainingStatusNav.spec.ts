import { describe, expect, it } from 'vitest'
import { h } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, type Pinia } from 'pinia'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import {
  createMemoryHistory,
  createRouter,
  RouterLink,
  RouterView,
  type RouteRecordRaw,
} from 'vue-router'

import i18n from '@/i18n'
import appRouter from '@/router'
import TrainingStatusNav from '@/features/trainingStatus/components/TrainingStatusNav.vue'
import TrainingStatusView from '@/features/trainingStatus/views/TrainingStatusView.vue'
import {
  TRAINING_STATUS_ZONES,
  trainingStatusTabFor,
} from '@/features/trainingStatus/trainingStatusNav'

const STUB = { template: '<div />' }

// The module's routes as the app declares them, each page on a stub and each redirect kept.
const moduleRoute = appRouter.options.routes.find((r) => r.path === '/training-status')
function stubbed(child: RouteRecordRaw): RouteRecordRaw {
  if (child.redirect) return { path: child.path, name: child.name, redirect: child.redirect }
  return { path: child.path, name: child.name, component: STUB }
}
const CHILDREN = (moduleRoute?.children ?? []).map(stubbed)

function moduleRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/training-status', component: STUB, children: CHILDREN }],
  })
}

describe('the training status tabs', () => {
  it('are the six pages, in order, the planning after the week', () => {
    expect(TRAINING_STATUS_ZONES.map((zone) => zone.name)).toEqual([
      'training-status-overview',
      'training-status-week',
      'training-status-planning',
      'training-status-load',
      'training-status-predictions',
      'training-status-fitness',
    ])
  })

  it('show six links on small screens, and no menu to open', async () => {
    const router = moduleRouter()
    await router.push('/training-status/overview')
    const wrapper = mount(TrainingStatusNav, {
      global: { plugins: [i18n, router, createPinia()] },
    })
    await flushPromises()

    // The desktop list is rendered too in jsdom: the small-screen row comes first.
    const row = wrapper.findAll('nav')[0]!
    expect(row.findAll('a').map((link) => link.text())).toEqual([
      'Today',
      'Week',
      'Planning',
      'Load',
      'Predictions',
      'Fitness',
    ])
    expect(wrapper.find('button[aria-haspopup="menu"]').exists()).toBe(false)
  })

  it('name the first page as its title does', () => {
    expect(i18n.global.t(TRAINING_STATUS_ZONES[0]!.labelKey)).toBe(
      i18n.global.t('trainingStatus.overview.title'),
    )
  })
})

describe('the settings page', () => {
  it('marks the week, opened from it or opened first, without a tab of its own', () => {
    expect(trainingStatusTabFor('training-status-settings', 'training-status-week')?.name).toBe(
      'training-status-week',
    )
    expect(trainingStatusTabFor('training-status-settings', null)?.name).toBe(
      'training-status-week',
    )
    expect(TRAINING_STATUS_ZONES.map((zone) => zone.name)).not.toContain('training-status-settings')
  })
})

describe('an address of the recovery page', () => {
  it('opens the fitness page at its recovery section', async () => {
    const router = moduleRouter()
    await router.push('/training-status/recovery')

    expect(router.currentRoute.value.name).toBe('training-status-fitness')
    expect(router.currentRoute.value.hash).toBe('#recovery')
  })
})

// The module inside the app's shell, so that leaving it is a real navigation.
function appWithModule() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/training-status', component: TrainingStatusView, children: CHILDREN },
      { path: '/elsewhere', name: 'elsewhere', component: STUB },
    ],
  })
}

const APP = { render: () => h(RouterView) }

function mountApp(router: ReturnType<typeof appWithModule>, pinia: Pinia) {
  const queryClient = new QueryClient()
  return mount(APP, {
    global: { plugins: [i18n, router, pinia, [VueQueryPlugin, { queryClient }]] },
  })
}

async function visit(router: ReturnType<typeof appWithModule>, ...paths: string[]) {
  for (const path of paths) await router.push(path)
  await flushPromises()
}

/** The `aria-current` of each tab: the small-screen row first, then the side card. */
function marks(wrapper: ReturnType<typeof mountApp>) {
  const navs = wrapper.findAll('nav')
  expect(navs).toHaveLength(2)
  return navs.map((nav) => nav.findAll('a').map((link) => link.attributes('aria-current') ?? '-'))
}

function lit(index: number, mark: 'page' | 'true') {
  const row = ['-', '-', '-', '-', '-', '-']
  row[index] = mark
  return [row, row]
}

describe('the way to the settings', () => {
  it('sits beside the module title, on every tab and on the settings page', async () => {
    const PAGES = [...TRAINING_STATUS_ZONES.map((zone) => zone.name), 'training-status-settings']
    for (const name of PAGES) {
      const router = appWithModule()
      await router.push({ name })
      await flushPromises()
      const wrapper = mountApp(router, createPinia())
      await flushPromises()

      const links = wrapper
        .findAllComponents(RouterLink)
        .filter(
          (link) => (link.props('to') as { name?: string }).name === 'training-status-settings',
        )
      const title = wrapper.get('h1').element.closest('header')
      expect({ name, links: links.length }).toEqual({ name, links: 1 })
      const link = links[0]!.element as HTMLElement
      expect(link.closest('header')).toBe(title)
      expect(link.closest('[data-testid="tab-band"]')).toBeNull()
      expect(link.getAttribute('aria-label')).toBe(i18n.global.t('trainingStatus.settings.title'))
      expect(link.getAttribute('title')).toBe(i18n.global.t('trainingStatus.settings.title'))
      expect({ name, current: link.getAttribute('aria-current') }).toEqual({
        name,
        current: name === 'training-status-settings' ? 'page' : null,
      })
      wrapper.unmount()
    }
  })
})

describe('the tab marked', () => {
  it('is the page shown, in the row and in the side card', async () => {
    const router = appWithModule()
    await visit(router, '/training-status/week')
    const wrapper = mountApp(router, createPinia())
    await flushPromises()

    expect(marks(wrapper)).toEqual(lit(1, 'page'))
  })

  it('on a page without a tab, is the tab it was opened from', async () => {
    const OPENED: [string[], number][] = [
      [['/training-status/week', '/training-status/session'], 1],
      [['/training-status/overview', '/training-status/strength/a'], 0],
      [['/training-status/load', '/training-status/activity/a1'], 3],
      [['/training-status/predictions', '/training-status/activity/a1'], 4],
      [['/training-status/load', '/training-status/data'], 3],
      [['/training-status/week', '/training-status/settings'], 1],
      [['/training-status/fitness', '/training-status/data', '/training-status/activity/a1'], 5],
    ]
    for (const [[from, ...then], tab] of OPENED) {
      const router = appWithModule()
      await visit(router, from!)
      const wrapper = mountApp(router, createPinia())
      await visit(router, ...then)

      const path = [from, ...then].join(' > ')
      expect({ path, marks: marks(wrapper) }).toEqual({ path, marks: lit(tab, 'true') })
      wrapper.unmount()
    }
  })

  it('on a page without a tab opened directly, is the tab it belongs to', async () => {
    const DIRECT: [string, number][] = [
      ['/training-status/session', 0],
      ['/training-status/strength/a', 1],
      ['/training-status/activity/a1', 3],
      ['/training-status/data', 5],
      ['/training-status/settings', 1],
    ]
    for (const [path, tab] of DIRECT) {
      const router = appWithModule()
      await visit(router, path)
      const wrapper = mountApp(router, createPinia())
      await flushPromises()

      expect({ path, marks: marks(wrapper) }).toEqual({ path, marks: lit(tab, 'true') })
      wrapper.unmount()
    }
  })

  it('is kept when the module is drawn again', async () => {
    const router = appWithModule()
    const pinia = createPinia()
    await visit(router, '/training-status/week')
    const first = mountApp(router, pinia)
    await visit(router, '/training-status/session')
    first.unmount()
    const wrapper = mountApp(router, pinia)
    await flushPromises()

    expect(marks(wrapper)).toEqual(lit(1, 'true'))
  })

  it('is forgotten once the module is left', async () => {
    const router = appWithModule()
    await visit(router, '/training-status/week')
    const wrapper = mountApp(router, createPinia())
    await visit(router, '/elsewhere', '/training-status/session')

    expect(marks(wrapper)).toEqual(lit(0, 'true'))
  })
})
