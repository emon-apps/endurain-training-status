<script setup lang="ts">
import { computed, ref, shallowRef, useTemplateRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  loadRouteLocation,
  onBeforeRouteLeave,
  type RouteLocationNormalizedLoaded,
  RouterView,
  useRoute,
  useRouter,
} from 'vue-router'

import TrainingStatusNav from '@/features/trainingStatus/components/TrainingStatusNav.vue'
import { useSwipe } from '@/features/trainingStatus/composables/useSwipe'
import { useTrainingStatusTabStore } from '@/features/trainingStatus/stores/trainingStatusTab'
import { TRAINING_STATUS_ZONES } from '@/features/trainingStatus/trainingStatusNav'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const tabs = useTrainingStatusTabStore()

type Side = 'next' | 'previous'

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

function neighbour(direction: Side) {
  const index = TRAINING_STATUS_ZONES.findIndex((zone) => zone.name === route.name)
  // A page without a tab is not in the list, and `-1 + 1` would open the first tab.
  if (index < 0) return undefined
  return TRAINING_STATUS_ZONES[index + (direction === 'next' ? 1 : -1)]
}

// The pages of the tabs either side, once loaded: `loadRouteLocation` fills the route record, which Vue does not watch.
const loaded = shallowRef<Record<string, RouteLocationNormalizedLoaded>>({})
watch(
  () => route.name,
  () => {
    for (const side of ['next', 'previous'] as const) {
      const tab = neighbour(side)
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

const band = useTemplateRef('band')
// The tab drawn beside the page while the finger slides it, `top` lowering it to the top of the screen.
interface Peer {
  name: string
  side: Side
  to: RouteLocationNormalizedLoaded
  top: number
}
const peer = shallowRef<Peer | null>(null)
// Once the finger is up: `tab` slides the band to the tab beside, `back` to the page, `jump` opens the tab at once.
const landing = ref<'tab' | 'back' | 'jump' | null>(null)
const held = ref(0)

function rest() {
  peer.value = null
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

// A finger that started in a field or in a `data-swipe` zone already moves something sideways there. One that goes
// down while the band still slides is left to the browser: caught mid-slide, the band would jump.
const swipe = useSwipe(
  (start) => landing.value === null && start.closest('[data-swipe]') === null,
  (direction) => {
    const tab = neighbour(direction)
    if (!tab) return
    if (peer.value?.name === tab.name && !reducedMotion()) {
      landing.value = 'tab'
      return
    }
    held.value = offset.value
    landing.value = 'jump'
    // `replace`, as the weeks turn: the app's back button walks `history.back()`.
    void router.replace({ name: tab.name }).finally(rest)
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
  if (peer.value?.side === side) return
  const tab = neighbour(side)
  const to = tab && loaded.value[tab.name]
  if (!tab || !to) {
    peer.value = null
    return
  }
  const top = Math.max(0, visibleTop() - (band.value?.getBoundingClientRect().top ?? 0))
  peer.value = { name: tab.name, side, to, top }
})

// The tab opened, by the slide or otherwise, is drawn by the main view in the same render the tab beside leaves.
watch(() => route.name, rest)

function landed(event: TransitionEvent) {
  if (event.propertyName !== 'transform') return
  if (landing.value === 'back') rest()
  else if (landing.value === 'tab' && peer.value) {
    void router.replace({ name: peer.value.name }).finally(rest)
  }
}

const shift = computed(() => {
  if (offset.value) return `${offset.value}px`
  if (landing.value === 'tab') return peer.value?.side === 'next' ? '-100%' : '100%'
  if (landing.value === 'back') return '0px'
  if (landing.value === 'jump') return `${held.value}px`
  return null
})
</script>

<template>
  <section class="flex flex-col gap-3">
    <div class="grid gap-3 lg:grid-cols-[16rem_minmax(0,1fr)] lg:items-start">
      <aside class="flex min-w-0 flex-col gap-3 lg:sticky lg:top-6">
        <header class="flex flex-col gap-1">
          <h1 class="text-page-title">{{ t('trainingStatus.title') }}</h1>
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
      >
        <!-- No transform at rest, where it would anchor `fixed` descendants; eased only once the finger is up. -->
        <!-- The tab beside is out of the flow: clipped to the page's height, it leaves the document's height alone. -->
        <div
          ref="band"
          data-testid="tab-band"
          :class="{
            'transition-transform duration-200 ease-out': landing === 'tab' || landing === 'back',
            'relative overflow-y-clip': peer,
          }"
          :style="shift ? { transform: `translateX(${shift})` } : undefined"
          @transitionend.self="landed"
          @transitioncancel.self="landed"
        >
          <RouterView />
          <div
            v-if="peer"
            data-testid="tab-peer"
            class="absolute w-full"
            :class="peer.side === 'next' ? 'left-full' : 'right-full'"
            :style="{ top: `${peer.top}px` }"
            aria-hidden="true"
            inert
          >
            <RouterView :route="peer.to" />
          </div>
        </div>
      </div>
    </div>
  </section>
</template>
