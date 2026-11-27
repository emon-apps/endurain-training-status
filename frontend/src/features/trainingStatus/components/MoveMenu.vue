<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { CalendarDays } from '@lucide/vue'

import type { SessionRole, SuggestedDay, Suggestion } from '@/features/trainingStatus/types'

import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  useCancelMoveMutation,
  useMoveSessionMutation,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import { useToasts } from '@/composables/useToasts'

const props = defineProps<{ suggestion: Suggestion; plan: SuggestedDay; role: SessionRole }>()

const { t, locale } = useI18n()
const toasts = useToasts()
const move = useMoveSessionMutation()
const cancel = useCancelMoveMutation()
const failed = () => toasts.error(t('trainingStatus.week.moveError'))

const moved = computed(() =>
  props.suggestion.moves.find((m) => m.role === props.role && m.day === props.plan.day),
)
const targets = computed(() =>
  props.suggestion.days.filter((d) => d.day !== props.plan.day && !d.is_done).map((d) => d.day),
)
/** "Vendredi 27", the way a day is picked in a week. */
function label(day: string): string {
  const text = new Date(`${day}T12:00:00`).toLocaleDateString(locale.value, {
    weekday: 'long',
    day: 'numeric',
  })
  return text.charAt(0).toLocaleUpperCase(locale.value) + text.slice(1)
}

const busy = computed(() => move.isPending.value || cancel.isPending.value)
</script>

<template>
  <DropdownMenu>
    <DropdownMenuTrigger as-child>
      <Button
        variant="ghost"
        size="icon"
        :disabled="busy"
        :aria-label="t('trainingStatus.week.move')"
        :title="t('trainingStatus.week.move')"
      >
        <CalendarDays class="size-5" aria-hidden="true" />
      </Button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="end">
      <DropdownMenuLabel>{{ t('trainingStatus.week.move') }}</DropdownMenuLabel>
      <DropdownMenuItem
        v-for="day in targets"
        :key="day"
        @select="move.mutate({ role, day }, { onError: failed })"
      >
        {{ label(day) }}
      </DropdownMenuItem>
      <template v-if="moved">
        <DropdownMenuSeparator />
        <DropdownMenuItem @select="cancel.mutate(moved.id, { onError: failed })">
          {{ t('trainingStatus.week.moveBack') }}
        </DropdownMenuItem>
      </template>
    </DropdownMenuContent>
  </DropdownMenu>
</template>
