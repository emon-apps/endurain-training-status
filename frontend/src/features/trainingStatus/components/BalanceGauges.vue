<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Balance } from '@/features/trainingStatus/types'

import EasyThresholdField from '@/features/trainingStatus/components/EasyThresholdField.vue'
import MoreInfo from '@/features/trainingStatus/components/MoreInfo.vue'
import {
  formatMinutes,
  formatNumber,
  formatPace,
  formatPercent,
} from '@/features/trainingStatus/utils/format'

const props = defineProps<{ balance: Balance; compact?: boolean }>()
const { t } = useI18n()

// The usual amount of fast running sits mid-bar, so more or less than usual reads at a glance.
const USUAL_AT = 50

function clamp(percent: number): number {
  return Math.min(98, Math.max(2, percent))
}

const headline = computed(() => {
  const { verdict, parts } = props.balance
  if (verdict) return t(`trainingStatus.balance.verdict.${verdict}`)
  const { share_low: low, share_high: high } = parts.low
  if (low === null || high === null) return t('trainingStatus.balance.neutral')
  return t('trainingStatus.balance.describe', {
    low: formatNumber(low * 100),
    high: formatPercent(high),
  })
})

const rows = computed(() => {
  const { parts } = props.balance
  const shares = (['low', 'high'] as const).map((key) => {
    const part = parts[key]
    const ranged = part.share_low !== null && part.share_high !== null
    return {
      key,
      fact: part.share === null ? '–' : formatPercent(part.share),
      at: part.share === null ? null : clamp(part.share * 100),
      band: ranged
        ? {
            left: `${part.share_low! * 100}%`,
            width: `${(part.share_high! - part.share_low!) * 100}%`,
          }
        : null,
      tick: null as number | null,
    }
  })
  const { minutes, usual_minutes: usual } = parts.fast
  let fact = '–'
  let at: number | null = null
  if (minutes !== null) {
    fact = formatMinutes(minutes)
    if (usual) {
      fact += ` · ${t('trainingStatus.balance.usual', { time: formatMinutes(usual) })}`
      at = clamp((minutes / usual) * USUAL_AT)
    }
  }
  return [...shares, { key: 'fast' as const, fact, at, band: null, tick: usual ? USUAL_AT : null }]
})
</script>

<template>
  <div class="flex flex-col gap-3">
    <p class="text-item-title">{{ headline }}</p>

    <div class="flex flex-col gap-2.5">
      <div v-for="row in rows" :key="row.key" class="flex flex-col gap-1">
        <div class="flex flex-wrap items-baseline justify-between gap-x-3">
          <span class="flex items-baseline gap-1.5">
            <span class="text-caption font-medium text-foreground">
              {{ t(`trainingStatus.balance.${row.key}`) }}
            </span>
            <span class="text-hint">{{ t(`trainingStatus.balance.${row.key}Hint`) }}</span>
          </span>
          <span class="ms-auto text-hint tabular-nums">{{ row.fact }}</span>
        </div>
        <div class="relative h-2.5 w-full rounded-full bg-foreground/10" aria-hidden="true">
          <div
            v-if="row.band"
            class="absolute inset-y-0 bg-primary/25"
            :style="{ left: row.band.left, width: row.band.width }"
          />
          <div
            v-if="row.tick !== null"
            class="absolute inset-y-0 w-px bg-muted-foreground"
            :style="{ left: `${row.tick}%` }"
          />
          <div
            v-if="row.at !== null"
            class="absolute top-1/2 h-4.5 w-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full border border-card bg-primary"
            :style="{ left: `${row.at}%` }"
          />
        </div>
      </div>
    </div>

    <template v-if="!compact">
      <EasyThresholdField :balance="balance" />
      <MoreInfo>
        <p>{{ t('trainingStatus.balance.sessions', balance.sessions) }}</p>
        <p v-if="balance.other_share > 0">
          {{ t('trainingStatus.balance.other', { share: formatPercent(balance.other_share) }) }}
        </p>
        <p>
          {{
            t(
              balance.easy_hr_entered
                ? 'trainingStatus.balance.explainEntered'
                : 'trainingStatus.balance.explainDefault',
              { hr: Math.round(balance.easy_hr), margin: balance.easy_hr_margin },
            )
          }}
        </p>
        <p>
          {{
            t('trainingStatus.balance.explainFast', {
              pace: balance.critical_pace ? formatPace(balance.critical_pace) : '–',
              fullPace: balance.fast_full_pace ? formatPace(balance.fast_full_pace) : '–',
              plain:
                balance.parts.fast.plain_minutes === null
                  ? '–'
                  : formatMinutes(balance.parts.fast.plain_minutes),
              seconds: balance.fast_min_seconds,
            })
          }}
        </p>
        <slot />
        <p>{{ t('trainingStatus.balance.disclaimer') }}</p>
      </MoreInfo>
    </template>
  </div>
</template>
