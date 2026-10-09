<script setup lang="ts">
import { Info } from '@lucide/vue'

defineProps<{ title: string }>()
</script>

<template>
  <details class="group rounded-card border border-border bg-card px-4 py-3">
    <summary
      class="flex cursor-pointer list-none items-center gap-2 text-caption font-medium text-foreground"
    >
      <Info class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      {{ title }}
    </summary>
    <div class="mt-2 flex flex-col gap-2 text-hint leading-relaxed">
      <slot />
    </div>
  </details>
</template>
