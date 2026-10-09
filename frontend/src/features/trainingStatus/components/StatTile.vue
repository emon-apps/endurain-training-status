<script setup lang="ts">
import { Card } from '@/components/ui/card'

defineProps<{ label: string; value: string; hint?: string }>()
</script>

<template>
  <Card padding="sm" class="flex min-w-0 flex-col gap-0.5">
    <span class="text-caption">{{ label }}</span>
    <span class="text-metric tabular-nums">{{ value }}</span>
    <span v-if="hint" class="text-hint">{{ hint }}</span>
    <slot />
  </Card>
</template>
