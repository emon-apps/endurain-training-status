<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { TrainingStatus } from '@/features/trainingStatus/types'

import MoreInfo from '@/features/trainingStatus/components/MoreInfo.vue'
import { statusWhy } from '@/features/trainingStatus/utils/why'

const props = defineProps<{ data: TrainingStatus }>()

const { t, locale } = useI18n()

const why = computed(() => statusWhy(props.data, t, locale.value))
</script>

<template>
  <MoreInfo v-if="why" :label="t('trainingStatus.overview.why')">
    <figure
      v-if="why.bars.length"
      class="flex flex-col gap-1"
      :aria-label="t('trainingStatus.why.bars')"
    >
      <div class="flex h-20 items-end gap-2">
        <div
          v-for="bar in why.bars"
          :key="bar.label"
          class="flex h-full min-w-0 flex-1 flex-col justify-end gap-0.5"
        >
          <span
            class="text-center text-caption tabular-nums"
            :class="bar.recent ? 'font-medium text-foreground' : 'text-muted-foreground'"
          >
            {{ bar.value }}
          </span>
          <div
            class="min-h-1 w-full rounded-t-sm"
            :class="bar.recent ? 'bg-effort' : 'bg-primary/30'"
            :style="{ height: `${bar.height * 70}%` }"
          />
        </div>
      </div>
      <div class="flex gap-2">
        <span
          v-for="bar in why.bars"
          :key="bar.label"
          class="min-w-0 flex-1 text-center text-caption"
          :class="bar.recent ? 'font-medium text-foreground' : 'text-muted-foreground'"
        >
          {{ bar.label }}
        </span>
      </div>
    </figure>
    <ul class="flex flex-col gap-1.5">
      <li v-for="line in why.lines" :key="line.text" class="flex flex-col">
        <span class="text-foreground tabular-nums">{{ line.text }}</span>
        <span v-if="line.details.length" class="tabular-nums">{{ line.details.join(' · ') }}</span>
      </li>
    </ul>
  </MoreInfo>
</template>
