<script setup lang="ts">
import { Check } from '@lucide/vue'

defineProps<{ label: string; done?: boolean; today?: boolean }>()
</script>

<template>
  <span
    class="inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-0.5 text-hint font-medium"
    :class="
      done
        ? 'bg-brand-light text-brand-mid dark:bg-brand-dark-surface dark:text-brand-dark-foreground'
        : today
          ? 'bg-effort/15 text-foreground'
          : 'bg-muted text-muted-foreground'
    "
  >
    <span
      v-if="done"
      class="flex size-4 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground"
      aria-hidden="true"
    >
      <Check class="size-3" aria-hidden="true" />
    </span>
    {{ label }}
  </span>
</template>
