<script setup lang="ts">
import type { Tone } from '@/features/trainingStatus/utils/verdicts'

import { Card } from '@/components/ui/card'
import { TONE_DOT } from '@/features/trainingStatus/utils/verdicts'

defineProps<{ tone: Tone; title: string; lines?: string[] }>()
</script>

<template>
  <Card padding="sm" class="flex items-start gap-3">
    <span
      class="mt-1.5 inline-block size-3 shrink-0 rounded-full"
      :class="TONE_DOT[tone]"
      aria-hidden="true"
    />
    <div class="flex min-w-0 flex-col gap-0.5">
      <span class="text-item-title">{{ title }}</span>
      <span v-for="line in lines ?? []" :key="line" class="text-hint">{{ line }}</span>
    </div>
  </Card>
</template>
