import { describe, expect, it } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

import i18n from '@/i18n'
import appRouter from '@/router'
import TrainingStatusNav from '@/features/trainingStatus/components/TrainingStatusNav.vue'
import { trainingStatusPageFor } from '@/features/trainingStatus/trainingStatusNav'

// The module's pages as the app declares them; the redirect to the overview is not a page.
const moduleRoute = appRouter.options.routes.find((r) => r.path === '/training-status')
const PAGES = (moduleRoute?.children ?? [])
  .filter((child) => typeof child.name === 'string' && !child.redirect)
  .map((child) => ({ name: child.name as string, path: `/${child.path}` }))

async function triggerText(name: string): Promise<string> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: PAGES.map((page) => ({ ...page, component: { template: '<div />' } })),
  })
  const page = PAGES.find((p) => p.name === name)
  expect(page, `no route named ${name}`).toBeDefined()
  await router.push(page!.path.replace(/:\w+/g, 'x'))
  const wrapper = mount(TrainingStatusNav, { global: { plugins: [i18n, router] } })
  await flushPromises()
  // The desktop list is rendered too in jsdom: only the menu trigger is read.
  const trigger = wrapper.find('button[aria-haspopup="menu"]')
  expect(trigger.exists(), 'no menu trigger on small screens').toBe(true)
  return trigger.text()
}

describe('the training status menu on small screens', () => {
  const t = i18n.global.t

  it('has a page to name for every page of the module', () => {
    expect(PAGES.length).toBeGreaterThan(6)
    const unnamed = PAGES.filter((page) => trainingStatusPageFor(page.name) === null)
    expect(unnamed).toEqual([])
  })

  it('names the section that is open', async () => {
    expect(await triggerText('training-status-overview')).toBe(t('trainingStatus.nav.overview'))
    expect(await triggerText('training-status-recovery')).toBe(t('trainingStatus.nav.recovery'))
  })

  it('names the week page after itself', async () => {
    expect(await triggerText('training-status-week')).toBe(t('trainingStatus.week.title'))
  })

  it('names the section a session, a strength session or an activity is opened from', async () => {
    expect(await triggerText('training-status-session')).toBe(t('trainingStatus.nav.overview'))
    expect(await triggerText('training-status-strength')).toBe(t('trainingStatus.nav.overview'))
    expect(await triggerText('training-status-activity')).toBe(t('trainingStatus.nav.data'))
  })
})
