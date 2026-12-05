<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { Check } from '@lucide/vue'

import type { StrengthExercise } from '@/features/trainingStatus/types'

import { Card } from '@/components/ui/card'
import { useCurrentUser } from '@/features/auth/composables/useCurrentUser'
import { useStrengthText } from '@/features/trainingStatus/composables/useStrengthText'
import { useTrainingStatusQuery } from '@/features/trainingStatus/composables/useTrainingStatus'
import SendToWatch from '@/features/trainingStatus/components/SendToWatch.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import { formatMinutes, formatWeekday } from '@/features/trainingStatus/utils/format'
import { strengthPlacement, strengthVerdict } from '@/features/trainingStatus/utils/suggestion'

const { t, locale } = useI18n()
const text = useStrengthText()
const route = useRoute()
const { data: currentUser } = useCurrentUser()

const query = useTrainingStatusQuery()

// A slot that is not one of the week's, typed by hand or kept from last week, reads as no session.
const session = computed(() =>
  query.data.value?.suggestion?.strength.sessions.find((s) => s.slot === route.params.slot),
)
const when = computed(() => {
  const s = session.value
  if (!s) return null
  if (s.day !== query.data.value?.suggestion?.day) return formatWeekday(s.day, locale.value)
  return t(
    s.is_done ? 'trainingStatus.strength.page.today' : 'trainingStatus.strength.page.tonight',
  )
})
// The server only sends the session of the day, and not once it is done.
const sendable = computed(() => {
  const s = session.value
  return !!s && s.day === query.data.value?.suggestion?.day && !s.is_done
})
const placement = computed(() => (session.value ? strengthPlacement(session.value) : undefined))

function duringRest(e: StrengthExercise): string {
  return t('trainingStatus.strength.duringRest', { exercise: text.label(e) ?? '' })
}

function details(e: StrengthExercise): string[] {
  return [text.reserve(e), text.hold(e), text.rest(e)].filter(
    (line): line is string => line !== null,
  )
}
</script>

<template>
  <StatusGate
    :title="t('trainingStatus.strength.page.title')"
    :subtitle="t('trainingStatus.strength.page.subtitle')"
    sub-page
  >
    <template #default>
      <template v-if="session">
        <header class="flex flex-col gap-1">
          <span class="text-caption tabular-nums" data-test="when">
            {{ when }} · {{ formatMinutes(session.minutes) }}
          </span>
          <h3 class="text-card-heading">{{ text.title(session) }}</h3>
          <p class="text-body text-foreground" data-test="verdict">
            {{ text.verdict(strengthVerdict(session)) }}
          </p>
        </header>

        <Card
          v-if="session.is_done"
          as="p"
          padding="sm"
          class="flex items-center gap-2 text-item-title"
          role="status"
        >
          <Check class="size-5 shrink-0 text-brand" aria-hidden="true" />
          {{ t('trainingStatus.strength.page.done') }}
        </Card>

        <p v-if="session.reasons.some((r) => r.code === 'no_heavy_load')" class="text-body">
          {{ t('trainingStatus.strength.reasons.no_heavy_load') }}
        </p>

        <Card
          v-for="(b, i) in session.blocks"
          :key="i"
          class="flex flex-col gap-3"
          data-test="block"
        >
          <h4 class="text-item-title">{{ text.block(b) }}</h4>
          <ul class="flex flex-col gap-3">
            <li
              v-for="(e, j) in b.exercises"
              :key="j"
              class="flex flex-col gap-0.5"
              data-test="exercise"
            >
              <div class="flex items-baseline justify-between gap-2">
                <span
                  v-if="text.label(e)"
                  class="min-w-0 text-body text-foreground"
                  data-test="label"
                >
                  {{ text.label(e) }}
                </span>
                <span
                  class="ms-auto shrink-0 text-body text-foreground tabular-nums"
                  data-test="dose"
                >
                  {{ text.dose(e) }}
                </span>
              </div>
              <span v-for="line in details(e)" :key="line" class="text-hint" data-test="detail">
                {{ line }}
              </span>
              <span v-if="text.cue(e)" class="text-hint" data-test="cue">{{ text.cue(e) }}</span>
              <!-- A copy kept offline from before has no `during_rest` at all. -->
              <div
                v-if="e.during_rest"
                class="flex items-baseline justify-between gap-2"
                data-test="during-rest"
              >
                <span class="min-w-0 text-body text-foreground">
                  {{ duringRest(e.during_rest) }}
                </span>
                <span class="ms-auto shrink-0 text-body text-foreground tabular-nums">
                  {{ text.dose(e.during_rest) }}
                </span>
              </div>
              <span
                v-if="e.during_rest && text.hold(e.during_rest)"
                class="text-hint"
                data-test="during-rest-hold"
              >
                {{ text.hold(e.during_rest) }}
              </span>
            </li>
          </ul>
        </Card>

        <p v-if="placement" class="text-body" data-test="placement">
          {{ text.reason(placement) }}
        </p>

        <SendToWatch
          v-if="currentUser?.isGarminConnectLinked && sendable"
          :key="session.slot"
          :strength="session.slot"
        />
      </template>
      <Card v-else class="flex flex-col gap-3">
        <p class="text-body text-foreground">{{ t('trainingStatus.strength.page.none') }}</p>
      </Card>
    </template>
  </StatusGate>
</template>
