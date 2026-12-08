<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { HeldSession } from '@/features/trainingStatus/types'

import { Card } from '@/components/ui/card'
import { useSuggestionText } from '@/features/trainingStatus/composables/useSuggestionText'
import { formatPace, formatPaceKm, formatSeconds } from '@/features/trainingStatus/utils/format'

const props = defineProps<{ session: HeldSession }>()

const { t } = useI18n()
const text = useSuggestionText()

const planned = computed(() => props.session.planned.session)
// A session run by feel, a hill, has no pace to set beside its target.
const paced = computed(() => planned.value?.pace_slow != null)
const target = computed(() => (paced.value && planned.value ? text.pace(planned.value) : null))
const withHr = computed(() => props.session.repetitions.some((rep) => rep.max_bpm != null))

function pace(stretch: { seconds: number; metres: number }): number | null {
  return stretch.metres > 0 ? stretch.seconds / (stretch.metres / 1000) : null
}

function plannedDuration(seconds: number | null | undefined): string {
  return seconds == null ? '–' : text.duration(seconds)
}

/** One duration when all recoveries fall on the same second, else the shortest and the longest. */
function recoveryRun(recoveries: HeldSession['recoveries']): string {
  const seconds = recoveries.map((r) => Math.round(r.seconds))
  const shortest = Math.min(...seconds)
  const longest = Math.max(...seconds)
  const duration =
    shortest === longest
      ? formatSeconds(shortest)
      : t('trainingStatus.predictions.range', {
          low: formatSeconds(shortest),
          high: formatSeconds(longest),
        })
  const paces = recoveries.map(pace).filter((p) => p != null)
  if (!paced.value || paces.length === 0) return duration
  const fastest = Math.min(...paces)
  const slowest = Math.max(...paces)
  const range =
    formatPace(fastest) === formatPace(slowest)
      ? formatPaceKm(fastest)
      : t('trainingStatus.predictions.range', {
          low: formatPace(fastest),
          high: formatPaceKm(slowest),
        })
  // Every value holds no-break spaces: at 360 dp the cell wraps between values, never inside one.
  return `${duration}\u00a0· ${range}`
}

const phases = computed(() => {
  const s = props.session
  const out: { key: string; label: string; planned: string; run: string }[] = [
    {
      key: 'warmup',
      label: t('trainingStatus.session.warmup'),
      planned: plannedDuration(planned.value?.warmup_seconds),
      run: formatSeconds(s.warmup_seconds),
    },
  ]
  if (s.recoveries.length > 0) {
    out.push({
      key: 'recovery',
      label: t('trainingStatus.activity.held.recovery'),
      planned: plannedDuration(planned.value?.recovery_seconds),
      run: recoveryRun(s.recoveries),
    })
  }
  out.push({
    key: 'cooldown',
    label: t('trainingStatus.session.cooldown'),
    planned: plannedDuration(planned.value?.cooldown_seconds),
    run: formatSeconds(s.cooldown_seconds),
  })
  return out
})

const repetitions = computed(() =>
  props.session.repetitions.map((rep, index) => {
    const p = pace(rep)
    return {
      rank: index + 1,
      duration: formatSeconds(rep.seconds),
      pace: p == null ? '–' : formatPace(p),
      hr: rep.max_bpm == null ? '–' : String(Math.round(rep.max_bpm)),
    }
  }),
)
</script>

<template>
  <Card padding="none" data-test="held-session">
    <div class="flex flex-col gap-1 px-4 pt-4">
      <h3 class="text-card-heading">
        {{ t('trainingStatus.today.planned', { title: text.title(session.planned) }) }}
      </h3>
      <p v-if="target" class="text-body tabular-nums">{{ target }}</p>
    </div>

    <table class="mt-2 w-full text-body">
      <thead>
        <tr class="border-b border-border text-caption">
          <td class="ps-4 pe-2 py-2" />
          <th scope="col" class="px-2 py-2 text-end align-bottom font-medium">
            {{ t('trainingStatus.activity.held.planned') }}
          </th>
          <th scope="col" class="ps-2 pe-4 py-2 text-end align-bottom font-medium">
            {{ t('trainingStatus.week.review.run') }}
          </th>
        </tr>
      </thead>
      <tbody class="divide-y divide-border">
        <tr v-for="phase in phases" :key="phase.key">
          <th scope="row" class="ps-4 pe-2 py-2 text-start font-normal">{{ phase.label }}</th>
          <td class="px-2 py-2 text-end whitespace-nowrap tabular-nums">{{ phase.planned }}</td>
          <td class="ps-2 pe-4 py-2 text-end tabular-nums text-foreground">{{ phase.run }}</td>
        </tr>
      </tbody>
    </table>

    <table class="mt-2 w-full text-meta tabular-nums">
      <thead>
        <tr class="border-y border-border text-caption">
          <th scope="col" class="ps-4 pe-2 py-2 text-start font-medium">
            {{ t('trainingStatus.activity.held.rep') }}
          </th>
          <th scope="col" class="px-2 py-2 text-end last:pe-4 font-medium">
            {{ t('trainingStatus.activity.col.duration') }}
          </th>
          <th v-if="paced" scope="col" class="px-2 py-2 text-end last:pe-4 font-medium">
            {{ t('trainingStatus.activity.col.pace') }}
          </th>
          <th v-if="withHr" scope="col" class="px-2 py-2 text-end last:pe-4 font-medium">
            {{ t('trainingStatus.activity.col.hr') }}
          </th>
        </tr>
      </thead>
      <tbody class="divide-y divide-border">
        <tr v-for="rep in repetitions" :key="rep.rank">
          <th scope="row" class="ps-4 pe-2 py-2 text-start font-normal">{{ rep.rank }}</th>
          <td class="px-2 py-2 text-end last:pe-4 whitespace-nowrap">{{ rep.duration }}</td>
          <td v-if="paced" class="px-2 py-2 text-end last:pe-4 whitespace-nowrap">
            {{ rep.pace }}
          </td>
          <td v-if="withHr" class="px-2 py-2 text-end last:pe-4 whitespace-nowrap">{{ rep.hr }}</td>
        </tr>
      </tbody>
    </table>
  </Card>
</template>
