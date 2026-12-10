<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { SuggestedSession } from '@/features/trainingStatus/types'

import { type PhaseKind, sessionProfile } from '@/features/trainingStatus/utils/suggestion'
import {
  formatMinutes,
  formatPace,
  formatPaceKm,
  formatSeconds,
} from '@/features/trainingStatus/utils/format'

/** `easyPaces`: the easy pace marked on the axis, one value or a range slow end first. */
const props = defineProps<{ session: SuggestedSession; easyPaces: number[]; compact?: boolean }>()

const { t } = useI18n()

// The colours of the week's easy and session bars (`WeekBody`): brand for easy running, effort
// for the work. A long run stays brand here, though the week marks its day apart in `bg-info`.
// A phase without a pace keeps only its outline.
const FILL: Record<PhaseKind, string> = {
  warmup: 'bg-brand',
  cooldown: 'bg-brand',
  work: 'bg-effort',
  recovery: 'bg-brand/50',
}
const OUTLINE: Record<PhaseKind, string> = {
  warmup: 'border-brand',
  cooldown: 'border-brand',
  work: 'border-effort bg-effort/10',
  recovery: 'border-brand',
}

const profile = computed(() => sessionProfile(props.session, props.easyPaces))

const bars = computed(() =>
  profile.value.bars.map((bar) => ({
    seconds: bar.seconds,
    height: `${bar.height * 100}%`,
    look: bar.paced ? FILL[bar.kind] : `border-2 border-b-0 border-dashed ${OUTLINE[bar.kind]}`,
  })),
)

const ticks = computed(() =>
  profile.value.ticks.map((tick) => {
    const paces = [...tick.paces].sort((a, b) => a - b).map(formatPace)
    const text = paces.join('–')
    return {
      text: props.compact ? text : `${text} /km`,
      bottom: `${tick.height * 100}%`,
    }
  }),
)

const label = computed(() => {
  const s = props.session
  const pace =
    s.pace_slow && s.pace_fast
      ? s.pace_slow === s.pace_fast
        ? formatPaceKm(s.pace_slow)
        : `${formatPaceKm(s.pace_fast)} – ${formatPaceKm(s.pace_slow)}`
      : t('trainingStatus.session.byFeel')
  const [slow, fast] = props.easyPaces
  const easy =
    fast === undefined ? formatPaceKm(slow!) : `${formatPaceKm(fast)} – ${formatPaceKm(slow!)}`
  const long = s.type === 'steady' || s.type === 'surges'
  return t(long ? 'trainingStatus.session.profileLong' : 'trainingStatus.session.profile', {
    warmup: formatMinutes(s.warmup_seconds / 60),
    easy,
    reps: s.reps,
    rep: formatSeconds(s.rep_seconds),
    pace,
    cooldown: formatMinutes(s.cooldown_seconds / 60),
  })
})
</script>

<template>
  <div class="flex gap-2" role="img" :aria-label="label">
    <div
      class="relative shrink-0 text-right tabular-nums text-muted-foreground"
      :class="compact ? 'w-16 text-micro' : 'w-24 text-hint'"
      aria-hidden="true"
    >
      <span
        v-for="tick in ticks"
        :key="tick.text"
        class="absolute right-0 translate-y-1/2 whitespace-nowrap leading-none"
        :style="{ bottom: tick.bottom }"
        >{{ tick.text }}</span
      >
    </div>
    <div
      class="relative flex flex-1 items-end gap-0.5 border-b border-border"
      :class="compact ? 'h-16' : 'h-40'"
    >
      <span
        v-for="tick in ticks"
        :key="tick.text"
        class="absolute inset-x-0 border-t border-dashed border-muted-foreground/40"
        :style="{ bottom: tick.bottom }"
        aria-hidden="true"
      />
      <div
        v-for="(bar, i) in bars"
        :key="i"
        class="relative basis-0 rounded-t-sm"
        :class="bar.look"
        :style="{ flexGrow: bar.seconds, height: bar.height }"
      />
    </div>
  </div>
</template>
