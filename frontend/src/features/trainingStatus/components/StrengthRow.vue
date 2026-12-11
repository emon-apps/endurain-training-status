<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { Dumbbell } from '@lucide/vue'

import type { StrengthSession, Suggestion } from '@/features/trainingStatus/types'

import DayTag from '@/features/trainingStatus/components/DayTag.vue'
import MoveMenu from '@/features/trainingStatus/components/MoveMenu.vue'
import WatchUpdateMark from '@/features/trainingStatus/components/WatchUpdateMark.vue'
import { DRAGGABLE_ROW, PRESSABLE_ROW } from '@/features/trainingStatus/composables/useDragToMove'
import { useStrengthText } from '@/features/trainingStatus/composables/useStrengthText'
import { strengthRole, strengthState } from '@/features/trainingStatus/utils/suggestion'
import { formatMinutes } from '@/features/trainingStatus/utils/format'

const props = defineProps<{
  session: StrengthSession
  suggestion: Suggestion
  /** The send of this session on the watch holds an older version of it. */
  toUpdate?: boolean
}>()

const { t } = useI18n()
const text = useStrengthText()

const state = computed(() => strengthState(props.session, props.suggestion))
const tag = computed(() => {
  switch (state.value) {
    case 'done':
      return t('trainingStatus.strength.state.done')
    case 'moved':
      return t('trainingStatus.strength.state.moved')
    case 'light':
      return t('trainingStatus.strength.state.light')
    default:
      return null
  }
})
</script>

<template>
  <div
    class="flex items-center gap-1 border-t border-border pe-1"
    :class="session.is_done ? PRESSABLE_ROW : DRAGGABLE_ROW"
    :data-move-role="session.is_done ? undefined : strengthRole(session)"
    :data-move-from="session.is_done ? undefined : session.day"
  >
    <RouterLink
      :to="{ name: 'training-status-strength', params: { slot: session.slot } }"
      class="flex min-w-0 flex-1 items-center gap-3 px-3 py-2"
    >
      <div class="flex w-10 shrink-0 justify-center">
        <Dumbbell class="size-5 text-muted-foreground" aria-hidden="true" />
      </div>
      <span class="w-1.5 self-stretch rounded-full bg-muted" aria-hidden="true" />
      <div class="flex min-w-0 flex-1 flex-col gap-0.5">
        <span class="text-item-title">{{ text.title(session) }}</span>
        <span class="text-body tabular-nums">{{ formatMinutes(session.minutes) }}</span>
      </div>
      <WatchUpdateMark v-if="toUpdate" />
      <DayTag v-if="tag" :label="tag" :done="state === 'done'" />
    </RouterLink>
    <MoveMenu
      v-if="!session.is_done"
      :suggestion="suggestion"
      :day="session.day"
      :role="strengthRole(session)"
      :name="text.title(session)"
    />
  </div>
</template>
