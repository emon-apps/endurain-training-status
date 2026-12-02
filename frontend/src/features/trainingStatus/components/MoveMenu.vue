<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { CalendarDays } from '@lucide/vue'

import type { SessionRole, Suggestion } from '@/features/trainingStatus/types'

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
import { moveOf, moveTargets } from '@/features/trainingStatus/utils/suggestion'
import { formatWeekday } from '@/features/trainingStatus/utils/format'
import { useToasts } from '@/composables/useToasts'

const props = defineProps<{
  suggestion: Suggestion
  day: string
  role: SessionRole
  name?: string
}>()

const { t, locale } = useI18n()
const toasts = useToasts()
const move = useMoveSessionMutation()
const cancel = useCancelMoveMutation()
const failed = () => toasts.error(t('trainingStatus.week.moveError'))

const moved = computed(() => moveOf(props.suggestion, props.role, props.day))
const targets = computed(() => moveTargets(props.suggestion, props.role, props.day))
// A strength session shares its row's day with a run: its button says which one it moves.
const title = computed(() =>
  props.name
    ? t('trainingStatus.week.moveNamed', { name: props.name })
    : t('trainingStatus.week.move'),
)

const busy = computed(() => move.isPending.value || cancel.isPending.value)
</script>

<template>
  <DropdownMenu>
    <DropdownMenuTrigger as-child>
      <Button variant="ghost" size="icon" :disabled="busy" :aria-label="title" :title="title">
        <CalendarDays class="size-5" aria-hidden="true" />
      </Button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="end">
      <DropdownMenuLabel>{{ title }}</DropdownMenuLabel>
      <DropdownMenuItem
        v-for="day in targets"
        :key="day"
        @select="move.mutate({ role, day }, { onError: failed })"
      >
        {{ formatWeekday(day, locale) }}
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
