<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import type { ActivitySummary, TrainingStatus } from '@/features/trainingStatus/types'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import MethodNote from '@/features/trainingStatus/components/MethodNote.vue'
import StatTile from '@/features/trainingStatus/components/StatTile.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import {
  formatDay,
  formatKm,
  formatMinutes,
  formatNumber,
  formatPercent,
  formatShortDuration,
  withUnit,
} from '@/features/trainingStatus/utils/format'
import { flagLabels } from '@/features/trainingStatus/utils/flags'

const { t, locale } = useI18n()

const PAGE = 15
const shown = ref(PAGE)

function share(counts: Record<string, number>, keys: string[]): string {
  const total = Object.values(counts).reduce((sum, n) => sum + n, 0)
  const part = keys.reduce((sum, key) => sum + (counts[key] ?? 0), 0)
  return total ? formatPercent(part / total) : '–'
}

function methodVariant(activity: ActivitySummary) {
  if (activity.method === 'strap') return 'secondary' as const
  if (activity.method === 'optical' || activity.method === 'repaired') return 'info' as const
  return 'warning' as const
}

function total(data: TrainingStatus): number {
  return data.activities_total - data.activities_pending
}
</script>

<template>
  <StatusGate :title="t('trainingStatus.data.title')" :subtitle="t('trainingStatus.data.subtitle')">
    <template #default="{ data }">
      <div class="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <StatTile
          :label="t('trainingStatus.data.analysed')"
          :value="formatNumber(total(data))"
          :hint="
            t('trainingStatus.data.analysedHint', { total: formatNumber(data.activities_total) })
          "
        />
        <StatTile
          :label="t('trainingStatus.data.strap')"
          :value="share(data.quality!.hr_sources, ['strap'])"
          :hint="t('trainingStatus.data.strapHint')"
        />
        <StatTile
          :label="t('trainingStatus.data.optical')"
          :value="share(data.quality!.hr_sources, ['optical'])"
          :hint="t('trainingStatus.data.opticalHint')"
        />
        <StatTile
          :label="t('trainingStatus.data.estimated')"
          :value="share(data.quality!.load_methods, ['pace', 'typical'])"
          :hint="t('trainingStatus.data.estimatedHint')"
        />
      </div>

      <Card padding="none" class="overflow-hidden">
        <div class="flex flex-col gap-1 px-4 pt-4">
          <h3 class="text-card-heading">{{ t('trainingStatus.data.recent') }}</h3>
          <p class="text-hint">{{ t('trainingStatus.data.recentHint') }}</p>
        </div>
        <ul class="mt-2 divide-y divide-border">
          <li
            v-for="activity in (data.activities ?? []).slice(0, shown)"
            :key="activity.activity_id"
            class="flex flex-col gap-1 px-4 py-2.5"
          >
            <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
              <RouterLink
                :to="{ name: 'activity', params: { id: activity.activity_id } }"
                class="min-w-0 flex-1 basis-full truncate text-item-title hover:underline sm:basis-0"
              >
                {{ activity.name }}
              </RouterLink>
              <Badge v-if="activity.race" variant="default">{{
                t('trainingStatus.data.race')
              }}</Badge>
              <Badge :variant="methodVariant(activity)">{{
                t(`trainingStatus.data.methods.${activity.method}`)
              }}</Badge>
              <span class="text-item-title tabular-nums">{{ formatNumber(activity.load) }}</span>
            </div>
            <span class="text-hint tabular-nums">
              {{ formatDay(activity.day, locale, true) }} ·
              {{ t(`trainingStatus.sports.${activity.sport}`, activity.sport) }} ·
              {{ formatMinutes(activity.minutes) }}
              <template v-if="activity.distance > 0">
                · {{ withUnit(formatKm(activity.distance), 'km') }}</template
              >
            </span>
            <span class="flex flex-wrap items-center gap-x-3 text-hint tabular-nums">
              <span>
                {{
                  t('trainingStatus.activity.row', {
                    low: formatNumber(activity.low),
                    high: formatNumber(activity.high),
                  })
                }}
                <template v-if="activity.fast_seconds > 0">
                  ·
                  {{
                    t('trainingStatus.activity.rowFast', {
                      time: formatShortDuration(activity.fast_seconds),
                    })
                  }}
                </template>
              </span>
              <RouterLink
                :to="{ name: 'training-status-activity', params: { id: activity.activity_id } }"
                class="text-primary hover:underline"
              >
                {{ t('trainingStatus.activity.analyse') }}
              </RouterLink>
            </span>
            <ul v-if="activity.flags.length" class="flex flex-wrap gap-1.5">
              <li v-for="flag in flagLabels(activity.flags, t)" :key="flag">
                <Badge variant="outline" class="font-normal">{{ flag }}</Badge>
              </li>
            </ul>
          </li>
        </ul>
        <div v-if="(data.activities?.length ?? 0) > shown" class="border-t border-border p-3">
          <Button variant="outline" class="w-full" @click="shown += PAGE">
            {{ t('trainingStatus.data.showMore') }}
          </Button>
        </div>
      </Card>

      <MethodNote :title="t('trainingStatus.method.title')">
        <p>{{ t('trainingStatus.method.data1') }}</p>
        <p>
          {{
            t('trainingStatus.method.data2', {
              seconds: data.quality!.short_gap_seconds,
              percent: formatPercent(data.quality!.max_invalid_share),
              grade: formatPercent(data.quality!.steep_grade),
            })
          }}
        </p>
        <p>
          {{
            t('trainingStatus.method.data4', {
              strap: formatPercent(data.load!.uncertainty.strap),
              optical: formatPercent(data.load!.uncertainty.optical),
            })
          }}
        </p>
        <p>
          {{
            t('trainingStatus.method.data3', {
              percent: formatPercent(data.predictions!.standard_tolerance),
            })
          }}
        </p>
      </MethodNote>
    </template>
  </StatusGate>
</template>
