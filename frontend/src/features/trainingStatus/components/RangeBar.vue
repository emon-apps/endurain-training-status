<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  low: number
  high: number
  value: number
  /** Shared scale so several bars can be compared. Defaults to the interval itself with some margin. */
  min?: number
  max?: number
}>()

const scale = computed(() => {
  const span = props.high - props.low
  const min = props.min ?? props.low - span * 0.15
  const max = props.max ?? props.high + span * 0.15
  const at = (v: number) => `${Math.min(100, Math.max(0, ((v - min) / (max - min)) * 100))}%`
  return {
    left: at(props.low),
    width: `${((props.high - props.low) / (max - min)) * 100}%`,
    value: at(props.value),
  }
})
</script>

<template>
  <div class="relative h-2.5 w-full rounded-full bg-foreground/10" aria-hidden="true">
    <div
      class="absolute inset-y-0 bg-primary/25"
      :style="{ left: scale.left, width: scale.width }"
    />
    <div
      class="absolute top-1/2 h-4.5 w-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full border border-card bg-primary"
      :style="{ left: scale.value }"
    />
  </div>
</template>
