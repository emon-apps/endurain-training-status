<script setup lang="ts">
import { ChevronRight } from '@lucide/vue'

defineProps<{ label: string }>()
</script>

<template>
  <details class="group">
    <summary
      class="inline-flex cursor-pointer list-none items-center gap-1 text-caption text-primary hover:underline"
    >
      <ChevronRight
        class="size-3.5 shrink-0 transition-transform group-open:rotate-90"
        aria-hidden="true"
      />
      {{ label }}
    </summary>
    <div class="mt-2 flex flex-col gap-2 text-hint leading-relaxed">
      <slot />
    </div>
  </details>
</template>
