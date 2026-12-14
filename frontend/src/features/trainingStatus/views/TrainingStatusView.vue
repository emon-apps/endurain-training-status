<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, useTemplateRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQueryClient } from '@tanstack/vue-query'
import { SlidersHorizontal } from '@lucide/vue'
import {
  loadRouteLocation,
  onBeforeRouteLeave,
  type RouteLocationNormalizedLoaded,
  RouterLink,
  RouterView,
  useRoute,
  useRouter,
} from 'vue-router'

import { Button } from '@/components/ui/button'
import TrainingStatusNav from '@/features/trainingStatus/components/TrainingStatusNav.vue'
import { useSwipe } from '@/features/trainingStatus/composables/useSwipe'
import { useTrainingStatusTabStore } from '@/features/trainingStatus/stores/trainingStatusTab'
import { TRAINING_STATUS_ZONES } from '@/features/trainingStatus/trainingStatusNav'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const tabs = useTrainingStatusTabStore()
const queryClient = useQueryClient()

type Side = 'next' | 'previous'
const SIDES = ['next', 'previous'] as const

// Kept in a store so that a shell drawn again inside the module keeps the tab.
watch(
  () => route.name,
  (name) => {
    const tab = TRAINING_STATUS_ZONES.find((zone) => zone.name === name)
    if (tab) tabs.openedFrom = tab.name
  },
  { immediate: true },
)
onBeforeRouteLeave(() => {
  tabs.openedFrom = null
})

// The page the band rests on: the route's, but ahead of it while the `replace` of a slide cut short runs.
const current = ref(String(route.name))

function neighbour(direction: Side) {
  const index = TRAINING_STATUS_ZONES.findIndex((zone) => zone.name === current.value)
  // A page without a tab is not in the list, and `-1 + 1` would open the first tab.
  if (index < 0) return undefined
  return TRAINING_STATUS_ZONES[index + (direction === 'next' ? 1 : -1)]
}

// The pages of the tab shown and of the tabs either side, once loaded: the tab shown is drawn beside the tab it gives
// way to. `loadRouteLocation` fills the route record, which Vue does not watch.
const loaded = shallowRef<Record<string, RouteLocationNormalizedLoaded>>({})
watch(
  current,
  (name) => {
    const shown = TRAINING_STATUS_ZONES.find((zone) => zone.name === name)
    for (const tab of [shown, ...SIDES.map(neighbour)]) {
      if (!tab || loaded.value[tab.name]) continue
      void loadRouteLocation(router.resolve({ name: tab.name })).then(
        (to) => {
          loaded.value = { ...loaded.value, [tab.name]: to }
        },
        // Not drawn beside: opening the tab reports the failure.
        () => undefined,
      )
    }
  },
  { immediate: true },
)

// The tabs either side drawn beside the page, by name.
const besides = ref<string[]>([])

// `to` is the route of a tab drawn beside, and of the tab shown until the router reaches it; then the tab shown reads
// the router's.
interface Panel {
  name: string
  side: Side | null
  to?: RouteLocationNormalizedLoaded
}

// The tab shown and the tabs drawn beside it, in the order of the tabs. A page without a tab has none beside it.
const panels = computed<Panel[]>(() => {
  const name = current.value
  if (!TRAINING_STATUS_ZONES.some((zone) => zone.name === name)) return [{ name, side: null }]
  return TRAINING_STATUS_ZONES.flatMap<Panel>((zone) => {
    if (zone.name === name) {
      return [{ name, side: null, to: name === route.name ? undefined : loaded.value[name] }]
    }
    const side = SIDES.find((s) => neighbour(s)?.name === zone.name)
    const to = loaded.value[zone.name]
    return side && to && besides.value.includes(zone.name) ? [{ name: zone.name, side, to }] : []
  })
})

const band = useTemplateRef('band')
// The tab the finger slides the page toward, `top` lowering it to the top of the screen.
interface Heading {
  name: string
  side: Side
  top: number
}
const heading = shallowRef<Heading | null>(null)
// Once the finger is up: `tab` slides the band to the tab beside, `back` to the page, `jump` opens the tab at once.
const landing = ref<'tab' | 'back' | 'jump' | null>(null)
const held = ref(0)

// Only the tab the finger heads for is lowered; the others wait at the top of the band.
function lowered(name: string) {
  return heading.value?.name === name ? heading.value.top : 0
}

// Out of the flow, and clipped to the band: the document keeps the height of the tab shown, and the clip leaves its
// focus rings and shadows alone.
const BESIDE: Record<Side, string> = {
  next: 'absolute bottom-0 left-full w-full overflow-clip',
  previous: 'absolute bottom-0 right-full w-full overflow-clip',
}

// Hidden but the tab the finger heads for: the margin that keeps focus rings clear would show 8 px of each.
function besideClass(name: string, side: Side) {
  return [BESIDE[side], heading.value?.name === name ? '' : 'invisible']
}

// The tab the band slides to once the finger is up: a finger may already land on it.
function arriving(name: string) {
  return landing.value === 'tab' && heading.value?.name === name
}

function rest() {
  heading.value = null
  landing.value = null
}

// What slides under the app's pinned top bar is hidden: the tab beside shows its top below the bar.
function visibleTop() {
  const bar = [...document.querySelectorAll('header')].find((el) =>
    ['sticky', 'fixed'].includes(getComputedStyle(el).position),
  )
  return bar ? Math.max(0, bar.getBoundingClientRect().bottom) : 0
}

const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

// A finger that goes down while the band still slides ends the slide where it was going, and swipes on from there:
// caught mid-slide, the band would jump. One that started in a field or in a `data-swipe` zone already moves something
// sideways there. While a tab opens at once, the band waits for the router.
const swipe = useSwipe(
  (start) => {
    if (landing.value === 'jump') return false
    if (landing.value) finish()
    return start.closest('[data-swipe]') === null
  },
  (direction) => {
    const tab = neighbour(direction)
    if (!tab) return
    if (heading.value?.name === tab.name && !reducedMotion()) {
      landing.value = 'tab'
      return
    }
    held.value = offset.value
    landing.value = 'jump'
    // `replace`, as the weeks turn: the app's back button walks `history.back()`.
    void router.replace({ name: tab.name }).finally(() => {
      if (landing.value === 'jump') rest()
    })
  },
)

// The page follows a finger only toward a tab it can open.
const offset = computed(() => {
  const dx = swipe.offset.value
  return dx !== 0 && neighbour(dx < 0 ? 'next' : 'previous') ? dx : 0
})

watch(offset, (dx) => {
  if (dx === 0) {
    if (landing.value === 'tab' || landing.value === 'jump') return
    if (reducedMotion()) rest()
    else landing.value = 'back'
    return
  }
  landing.value = null
  const side = dx < 0 ? 'next' : 'previous'
  if (heading.value?.side === side) return
  const tab = neighbour(side)
  if (!tab || !loaded.value[tab.name]) {
    heading.value = null
    return
  }
  // A finger quicker than the browser's idle time: the tab it heads for is drawn now, under it.
  if (!besides.value.includes(tab.name)) besides.value = [...besides.value, tab.name]
  const top = Math.max(0, visibleTop() - (band.value?.getBoundingClientRect().top ?? 0))
  heading.value = { name: tab.name, side, top }
})

function landed(event: TransitionEvent) {
  if (event.propertyName === 'transform') finish()
}

// The band where its slide was going: back in place, or on the tab it slid to, opened now. A navigation that fails
// puts the band back on the tab the router stayed on.
function finish() {
  if (landing.value === 'back') return rest()
  if (landing.value !== 'tab' || !heading.value) return
  const name = heading.value.name
  arrive(name)
  // Unless a newer slide moved the band on, whose address cancelled this one.
  void router.replace({ name }).finally(() => {
    if (current.value === name) arrive(String(route.name))
  })
}

const shift = computed(() => {
  if (offset.value) return `${offset.value}px`
  if (landing.value === 'tab') return heading.value?.side === 'next' ? '-100%' : '100%'
  if (landing.value === 'back') return '0px'
  if (landing.value === 'jump') return `${held.value}px`
  return null
})

// A tab drawn beside the page is mounted when the browser has nothing else to do, one at a time, and at the latest
// after `DEADLINE` ms: a phone never idle would otherwise wait for the finger to draw it.
const DEADLINE = 500

// `requestIdleCallback` is missing from jsdom and older Safari: there the deadline alone draws the tab.
function whenIdle(run: () => void) {
  if (typeof window.requestIdleCallback === 'function') {
    const id = window.requestIdleCallback(run, { timeout: DEADLINE })
    return () => window.cancelIdleCallback(id)
  }
  const id = setTimeout(run, DEADLINE)
  return () => clearTimeout(id)
}

// Fingers on the page, from touch events: the browser cancels the pointer once it takes the finger to scroll, and a
// finger on a field or a chart is never the swipe's, yet both are still down.
const fingers = ref(0)
function countFingers(event: TouchEvent) {
  fingers.value = event.touches.length
}

// A page mounted while a finger is down or the band moves would hold up the frames under the finger: the deadline
// waits for the page to be at rest.
const busy = computed(() => fingers.value > 0 || landing.value !== null)

function toDraw() {
  return SIDES.map(neighbour).find(
    (tab) => tab && loaded.value[tab.name] && !besides.value.includes(tab.name),
  )
}

let planned: (() => void) | null = null
function unplan() {
  planned?.()
  planned = null
}
function plan() {
  if (planned || busy.value || !toDraw()) return
  planned = whenIdle(() => {
    planned = null
    const tab = toDraw()
    if (busy.value || !tab) return
    besides.value = [...besides.value, tab.name]
    plan()
  })
}

// Whether the band last reached a tab kept beside, for the route change that follows.
let keptArrival = false

// The slide is over once the tab changes, by the slide or otherwise. The tab given way to stays drawn when it is
// beside the new one, and so does a tab already drawn there.
function arrive(name: string) {
  const from = current.value
  if (name === from) return
  keptArrival = besides.value.includes(name)
  current.value = name
  rest()
  unplan()
  const kept = [...besides.value, from]
  besides.value = SIDES.flatMap((side) => {
    const tab = neighbour(side)
    return tab && kept.includes(tab.name) ? [tab.name] : []
  })
  plan()
}

watch(
  () => route.name,
  (name) => {
    arrive(String(name))
    // A tab kept beside is not mounted again, so nothing else reads what went stale while it waited: every active stale
    // query is read again, after the router's `afterEach` hooks. A read still running is kept, not started twice.
    if (keptArrival)
      void queryClient.refetchQueries({ type: 'active', stale: true }, { cancelRefetch: false })
    keptArrival = false
  },
)
watch(loaded, plan)
watch(busy, (now) => {
  if (!now) plan()
})
onBeforeUnmount(unplan)
</script>

<template>
  <section class="flex flex-col gap-3">
    <div class="grid gap-3 lg:grid-cols-[16rem_minmax(0,1fr)] lg:items-start">
      <aside class="flex min-w-0 flex-col gap-3 lg:sticky lg:top-6">
        <header class="flex flex-col gap-1">
          <div class="flex items-center justify-between gap-3">
            <h1 class="min-w-0 text-page-title">{{ t('trainingStatus.title') }}</h1>
            <Button as-child variant="ghost" size="icon" class="size-12 shrink-0">
              <RouterLink
                :to="{ name: 'training-status-settings' }"
                :aria-label="t('trainingStatus.settings.title')"
                :title="t('trainingStatus.settings.title')"
              >
                <SlidersHorizontal aria-hidden="true" />
              </RouterLink>
            </Button>
          </div>
          <p class="hidden text-body lg:block">{{ t('trainingStatus.subtitle') }}</p>
        </header>
        <TrainingStatusNav />
      </aside>
      <!-- `pan-y pinch-zoom` leaves scroll and zoom to the browser, which cancels the pointer when it takes it. -->
      <!-- Literal: on WebView 113 the composed touch utilities computed `auto`, and no swipe got through. -->
      <!-- The margin keeps focus rings clear of the clip a sliding page needs. -->
      <div
        class="-mx-2 min-w-0 overflow-x-clip px-2 [touch-action:pan-y_pinch-zoom]"
        @pointerdown="swipe.onDown"
        @pointermove="swipe.onMove"
        @pointerup="swipe.onUp"
        @pointercancel="swipe.onCancel"
        @touchstart.passive="countFingers"
        @touchend="countFingers"
        @touchcancel="countFingers"
      >
        <!-- No transform at rest, where it would anchor `fixed` descendants; eased only once the finger is up. -->
        <div
          ref="band"
          data-testid="tab-band"
          class="relative"
          :class="{
            'transition-transform duration-200 ease-out': landing === 'tab' || landing === 'back',
          }"
          :style="shift ? { transform: `translateX(${shift})` } : undefined"
          @transitionend.self="landed"
          @transitioncancel.self="landed"
        >
          <!-- Keyed by tab: the tab beside the finger slid in is the one shown once it arrives, never drawn again. -->
          <!-- `inert` on a tab beside: its controls still act on the address, so an arrow of the week beside would
               write `?week=` into the address of the tab shown, and the keyboard would walk into a page off screen. -->
          <!-- Lifted from the tab the band slides to, so that a finger landing on it finds its charts and fields; it
               stays `aria-hidden` until it is the tab shown. -->
          <div
            v-for="panel in panels"
            :key="panel.name"
            :data-testid="panel.side ? 'tab-peer' : 'tab-open'"
            :class="panel.side && besideClass(panel.name, panel.side)"
            :style="panel.side ? { top: `${lowered(panel.name)}px` } : undefined"
            :aria-hidden="panel.side ? 'true' : undefined"
            :inert="panel.side && !arriving(panel.name) ? true : undefined"
          >
            <RouterView :route="panel.to" />
          </div>
        </div>
      </div>
    </div>
  </section>
</template>
