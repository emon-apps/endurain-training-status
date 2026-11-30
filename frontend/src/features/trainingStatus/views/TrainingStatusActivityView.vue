<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { ArrowLeft, Flag } from '@lucide/vue'

import type { ActivityDetail } from '@/features/trainingStatus/types'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import MoreInfo from '@/features/trainingStatus/components/MoreInfo.vue'
import { ErrorState } from '@/components/ui/error-state'
import { Skeleton } from '@/components/ui/skeleton'
import StatTile from '@/features/trainingStatus/components/StatTile.vue'
import {
  useActivityDetailQuery,
  useRaceFlagMutation,
} from '@/features/trainingStatus/composables/useTrainingStatus'
import {
  formatDay,
  formatKm,
  formatMinutes,
  formatNumber,
  formatPace,
  formatPercent,
  formatSeconds,
  formatShortDuration,
  withUnit,
} from '@/features/trainingStatus/utils/format'
import { flagLabels } from '@/features/trainingStatus/utils/flags'
import { rowVersion } from '@/services/ifMatch'

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()

// Return to wherever the reader came from; the data page is the fallback on a direct visit.
function back(): void {
  if (window.history.state?.back) router.back()
  else router.push({ name: 'training-status-data' })
}
const activityId = computed(() => String(route.params.id))
const query = useActivityDetailQuery(activityId)
const raceFlag = useRaceFlagMutation()

function setRace(detail: ActivityDetail, isRace: boolean | null): void {
  raceFlag.mutate({ activityId: detail.activity_id, isRace, version: rowVersion(detail.version) })
}

function clock(seconds: number): string {
  const total = Math.round(seconds)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = String(total % 60).padStart(2, '0')
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`
}

function share(detail: ActivityDetail, value: number): string {
  const total = detail.low + detail.high
  return total > 0 ? formatPercent(value / total) : '–'
}
</script>

<template>
  <section class="flex min-w-0 flex-col gap-3">
    <button
      type="button"
      class="flex items-center gap-1.5 self-start text-hint hover:underline"
      @click="back"
    >
      <ArrowLeft class="size-4" aria-hidden="true" />
      {{ t('trainingStatus.activity.back') }}
    </button>

    <div v-if="query.isPending.value" class="flex flex-col gap-3" aria-busy="true">
      <Skeleton class="h-24 w-full" />
      <Skeleton class="h-64 w-full" />
    </div>
    <ErrorState
      v-else-if="query.isError.value || !query.data.value"
      :title="t('trainingStatus.error.title')"
      :description="t('trainingStatus.error.description')"
    />
    <template v-else>
      <header class="flex flex-col gap-1">
        <h2 class="text-page-title">{{ query.data.value.name }}</h2>
        <p class="text-body tabular-nums">
          {{ formatDay(query.data.value.day, locale, true) }} ·
          {{ t(`trainingStatus.sports.${query.data.value.sport}`, query.data.value.sport) }} ·
          {{ formatMinutes(query.data.value.minutes) }}
          <template v-if="query.data.value.distance > 0">
            · {{ withUnit(formatKm(query.data.value.distance, 2), 'km') }}</template
          >
          ·
          <RouterLink
            :to="{ name: 'activity', params: { id: query.data.value.activity_id } }"
            class="text-primary hover:underline"
          >
            {{ t('trainingStatus.activity.open') }}
          </RouterLink>
        </p>
        <div
          v-if="query.data.value.sport === 'running'"
          class="mt-1 flex flex-wrap items-center gap-2"
        >
          <Badge v-if="query.data.value.race" variant="default">{{
            t('trainingStatus.data.race')
          }}</Badge>
          <Button
            v-if="query.data.value.is_race === true"
            size="sm"
            variant="ghost"
            :disabled="raceFlag.isPending.value"
            @click="setRace(query.data.value, null)"
          >
            {{ t('trainingStatus.predictions.unconfirm') }}
          </Button>
          <Button
            v-else
            size="sm"
            variant="outline"
            :disabled="raceFlag.isPending.value"
            @click="setRace(query.data.value, true)"
          >
            <Flag class="size-3.5" aria-hidden="true" />
            {{ t('trainingStatus.predictions.confirm') }}
          </Button>
        </div>
      </header>

      <div class="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <StatTile
          :label="t('trainingStatus.activity.load')"
          :value="formatNumber(query.data.value.load)"
          :hint="t(`trainingStatus.data.methods.${query.data.value.method}`)"
        />
        <StatTile
          :label="t('trainingStatus.activity.low')"
          :value="formatNumber(query.data.value.low)"
          :hint="
            t('trainingStatus.activity.share', {
              share: share(query.data.value, query.data.value.low),
            })
          "
        />
        <StatTile
          :label="t('trainingStatus.activity.high')"
          :value="formatNumber(query.data.value.high)"
          :hint="
            t('trainingStatus.activity.share', {
              share: share(query.data.value, query.data.value.high),
            })
          "
        />
        <StatTile
          :label="t('trainingStatus.activity.fast')"
          :value="formatShortDuration(query.data.value.fast_seconds)"
          :hint="
            t('trainingStatus.activity.fastHint', {
              pace: formatPace(query.data.value.critical_pace),
            })
          "
        />
      </div>

      <Card padding="none" class="overflow-hidden">
        <div class="flex flex-col gap-1 px-4 pt-4">
          <h3 class="text-card-heading">{{ t('trainingStatus.activity.boutsTitle') }}</h3>
          <p class="text-hint">
            {{
              t('trainingStatus.activity.boutsHint', {
                pace: formatPace(query.data.value.critical_pace),
              })
            }}
          </p>
          <MoreInfo>
            <p>
              {{
                t('trainingStatus.activity.boutsMore', {
                  seconds: query.data.value.fast_min_seconds,
                })
              }}
            </p>
          </MoreInfo>
        </div>
        <p v-if="query.data.value.bouts.length === 0" class="px-4 py-4 text-body">
          {{ t('trainingStatus.activity.noBouts') }}
        </p>
        <div v-else class="mt-2 overflow-x-auto">
          <table class="w-full text-sm tabular-nums">
            <thead>
              <tr class="border-b border-border text-caption">
                <th class="px-4 py-2 text-start font-medium">
                  {{ t('trainingStatus.activity.col.start') }}
                </th>
                <th class="px-3 py-2 text-end font-medium">
                  {{ t('trainingStatus.activity.col.duration') }}
                </th>
                <th class="px-3 py-2 text-end font-medium">
                  {{ t('trainingStatus.activity.col.distance') }}
                </th>
                <th class="px-3 py-2 text-end font-medium">
                  {{ t('trainingStatus.activity.col.pace') }}
                </th>
                <th class="hidden px-3 py-2 text-end font-medium sm:table-cell">
                  {{ t('trainingStatus.activity.col.best') }}
                </th>
                <th class="hidden px-3 py-2 text-end font-medium sm:table-cell">
                  {{ t('trainingStatus.activity.col.cadence') }}
                </th>
                <th class="hidden px-3 py-2 text-end font-medium sm:table-cell">
                  {{ t('trainingStatus.activity.col.hr') }}
                </th>
              </tr>
            </thead>
            <tbody class="divide-y divide-border">
              <tr v-for="bout in query.data.value.bouts" :key="bout.start">
                <td class="px-4 py-2">{{ clock(bout.start) }}</td>
                <td class="px-3 py-2 text-end">{{ formatSeconds(bout.seconds) }}</td>
                <td class="px-3 py-2 text-end">
                  {{ withUnit(formatNumber(bout.metres), 'm') }}
                </td>
                <td class="px-3 py-2 text-end">{{ formatPace(1000 / bout.mean_speed) }}</td>
                <td class="hidden px-3 py-2 text-end sm:table-cell">
                  {{ formatPace(1000 / bout.max_speed) }}
                </td>
                <td class="hidden px-3 py-2 text-end sm:table-cell">
                  {{ bout.cadence ? Math.round(bout.cadence) : '–' }}
                </td>
                <td class="hidden px-3 py-2 text-end sm:table-cell">
                  {{ bout.max_hr ? Math.round(bout.max_hr) : '–' }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </Card>

      <Card class="flex flex-col gap-2">
        <h3 class="text-card-heading">{{ t('trainingStatus.activity.flagsTitle') }}</h3>
        <ul v-if="query.data.value.flags.length" class="flex flex-wrap gap-1.5">
          <li v-for="flag in flagLabels(query.data.value.flags, t)" :key="flag">
            <Badge variant="outline" class="font-normal">{{ flag }}</Badge>
          </li>
        </ul>
        <p v-else class="text-hint">{{ t('trainingStatus.activity.noFlags') }}</p>
      </Card>
    </template>
  </section>
</template>
