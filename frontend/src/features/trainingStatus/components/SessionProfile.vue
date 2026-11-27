<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { SuggestedSession } from '@/features/trainingStatus/types'

import { type PhaseKind, sessionPhases } from '@/features/trainingStatus/utils/suggestion'
import { formatMinutes, formatSeconds } from '@/features/trainingStatus/utils/format'

const props = defineProps<{ session: SuggestedSession; compact?: boolean }>()

const { t } = useI18n()

// Bar height tells the effort; the colour tells the phase.
const LOOK: Record<PhaseKind, string> = {
  warmup: 'h-1/3 bg-info',
  cooldown: 'h-1/3 bg-info',
  work: 'h-full bg-hr',
  recovery: 'h-1/5 bg-brand/50',
}

const phases = computed(() => sessionPhases(props.session))

const label = computed(() =>
  t('trainingStatus.session.profile', {
    warmup: formatMinutes(props.session.warmup_seconds / 60),
    reps: props.session.reps,
    rep: formatSeconds(props.session.rep_seconds),
    cooldown: formatMinutes(props.session.cooldown_seconds / 60),
  }),
)
</script>

<template>
  <div
    class="flex items-end gap-0.5"
    :class="compact ? 'h-14' : 'h-36 border-b border-border'"
    role="img"
    :aria-label="label"
  >
    <div
      v-for="(phase, i) in phases"
      :key="i"
      class="basis-0 rounded-t-sm"
      :class="LOOK[phase.kind]"
      :style="{ flexGrow: phase.seconds }"
    />
  </div>
</template>
