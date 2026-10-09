<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ share: [number, number, number]; labels: [string, string, string] }>()

// One hue, light to dark, since the zones are ordered by intensity.
const CLASSES = ['bg-primary/30', 'bg-primary/65', 'bg-primary']

const segments = computed(() =>
  props.share.map((value, i) => ({
    width: `${(value * 100).toFixed(1)}%`,
    percent: `${Math.round(value * 100)} %`,
    label: props.labels[i],
    cls: CLASSES[i],
  })),
)
</script>

<template>
  <div class="flex flex-col gap-2">
    <div class="flex h-3 w-full gap-0.5 overflow-hidden rounded-full">
      <div
        v-for="s in segments"
        :key="s.label"
        :class="s.cls"
        :style="{ width: s.width }"
        :title="`${s.label}: ${s.percent}`"
      />
    </div>
    <ul class="flex flex-wrap gap-x-4 gap-y-1 text-caption">
      <li v-for="s in segments" :key="s.label" class="flex items-center gap-1.5">
        <span class="inline-block size-2.5 shrink-0 rounded-xs" :class="s.cls" aria-hidden="true" />
        <span>{{ s.label }}</span>
        <span class="font-medium text-foreground tabular-nums">{{ s.percent }}</span>
      </li>
    </ul>
  </div>
</template>
