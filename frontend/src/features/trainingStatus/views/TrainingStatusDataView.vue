<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { ActivitySummary, LoadMethod, TrainingStatus } from '@/features/trainingStatus/types'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import ActivityRow from '@/features/trainingStatus/components/ActivityRow.vue'
import StatTile from '@/features/trainingStatus/components/StatTile.vue'
import StatusGate from '@/features/trainingStatus/components/StatusGate.vue'
import { formatNumber, formatPercent } from '@/features/trainingStatus/utils/format'

const { t } = useI18n()

const PAGE = 15
const shown = ref(PAGE)
const NOT_MEASURED_AS_IS: LoadMethod[] = ['pace', 'typical', 'assumed', 'repaired']

function share(value: number | null): string {
  return value === null ? '–' : formatPercent(value)
}

function toCheck(data: TrainingStatus): ActivitySummary[] {
  return (data.activities ?? []).filter(
    (activity) => activity.flags.length > 0 || NOT_MEASURED_AS_IS.includes(activity.method),
  )
}

function total(data: TrainingStatus): number {
  return data.activities_total - data.activities_pending
}
</script>

<template>
  <StatusGate
    :title="t('trainingStatus.data.title')"
    :subtitle="t('trainingStatus.data.subtitle')"
    sub-page
  >
    <template #default="{ data }">
      <div class="flex flex-col gap-3">
        <Badge variant="outline" class="self-start">
          {{ t(`trainingStatus.confidence.${data.status.confidence}`) }}
        </Badge>
        <div v-if="data.status.confidence_measures" class="grid grid-cols-2 gap-3 sm:grid-cols-3">
          <StatTile
            :label="t('trainingStatus.data.strapShare')"
            :value="share(data.status.confidence_measures.strap_share)"
            :hint="t('trainingStatus.data.lastDays')"
          />
          <StatTile
            :label="t('trainingStatus.data.estimatedShare')"
            :value="share(data.status.confidence_measures.estimated_share)"
            :hint="t('trainingStatus.data.lastDays')"
          />
          <StatTile
            :label="t('trainingStatus.data.nightMarkers')"
            :value="`${formatNumber(data.status.confidence_measures.night_markers)}/3`"
          />
        </div>
      </div>

      <div v-if="data.activities_pending > 0" class="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <StatTile
          :label="t('trainingStatus.data.analysed')"
          :value="formatNumber(total(data))"
          :hint="
            t('trainingStatus.data.analysedHint', { total: formatNumber(data.activities_total) })
          "
        />
      </div>

      <Card v-if="toCheck(data).length" padding="none" class="overflow-hidden">
        <h3 class="px-4 pt-4 text-card-heading">
          {{ t('trainingStatus.data.toCheck', { count: formatNumber(toCheck(data).length) }) }}
        </h3>
        <ul class="mt-2 divide-y divide-border">
          <li v-for="activity in toCheck(data)" :key="activity.activity_id">
            <ActivityRow :activity="activity" />
          </li>
        </ul>
      </Card>

      <Card padding="none" class="overflow-hidden">
        <h3 class="px-4 pt-4 text-card-heading">{{ t('trainingStatus.data.recent') }}</h3>
        <ul class="mt-2 divide-y divide-border">
          <li
            v-for="activity in (data.activities ?? []).slice(0, shown)"
            :key="activity.activity_id"
          >
            <ActivityRow :activity="activity" />
          </li>
        </ul>
        <div v-if="(data.activities?.length ?? 0) > shown" class="border-t border-border p-3">
          <Button variant="outline" class="w-full" @click="shown += PAGE">
            {{ t('trainingStatus.data.showMore') }}
          </Button>
        </div>
      </Card>
    </template>
  </StatusGate>
</template>
