<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { formatPercent } from '@/features/trainingStatus/utils/format'
import { ZONES } from '@/features/trainingStatus/utils/zones'

const props = defineProps<{ share: [number, number, number]; legend?: boolean }>()
const { t } = useI18n()

const segments = computed(() =>
  ZONES.map((zone, i) => {
    const value = props.share[i]!
    const label = t(`trainingStatus.intensity.${zone.key}`)
    const percent = formatPercent(value)
    return {
      key: zone.key,
      cls: zone.cls,
      width: `${(value * 100).toFixed(1)}%`,
      label,
      percent,
      title: `${label}: ${percent}`,
    }
  }),
)
</script>

<template>
  <div class="flex flex-col gap-2">
    <div class="flex h-3 w-full gap-0.5 overflow-hidden rounded-full">
      <div
        v-for="s in segments"
        :key="s.key"
        :class="s.cls"
        :style="{ width: s.width }"
        :title="s.title"
      />
    </div>
    <ul v-if="legend" class="flex flex-wrap gap-x-4 gap-y-1 text-caption">
      <li v-for="s in segments" :key="s.key" class="flex items-center gap-1.5">
        <span class="inline-block size-2.5 shrink-0 rounded-xs" :class="s.cls" aria-hidden="true" />
        <span>{{ s.label }}</span>
        <span class="font-medium text-foreground tabular-nums">{{ s.percent }}</span>
      </li>
    </ul>
  </div>
</template>
