<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { ChevronRight } from '@lucide/vue'

defineProps<{ label?: string }>()

const { t } = useI18n()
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
      {{ label ?? t('trainingStatus.more') }}
    </summary>
    <div class="mt-2 flex flex-col gap-2 text-hint leading-relaxed">
      <slot />
    </div>
  </details>
</template>
