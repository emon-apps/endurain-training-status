<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Watch } from '@lucide/vue'

import type { SentWorkout } from '@/features/integrations/types'

import { Button } from '@/components/ui/button'
import { useWatchActions } from '@/features/trainingStatus/composables/useWatchSends'

// Kept mounted once its sends are gone, so that the line saying how the removal went stays.
defineProps<{ sends: SentWorkout[] }>()

const { t } = useI18n()
const { remove, running, message } = useWatchActions()
</script>

<template>
  <div
    v-if="sends.length || message"
    class="flex flex-col gap-2 border-t border-border px-3 py-2"
    data-test="watch-leftovers"
  >
    <div
      v-for="sent in sends"
      :key="sent.id"
      class="flex flex-wrap items-center gap-x-3 gap-y-1"
      data-test="watch-leftover"
    >
      <Watch class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      <span class="min-w-0 flex-1 text-body">
        {{
          sent.kind === 'run'
            ? t('trainingStatus.session.watch.runLeft')
            : t('trainingStatus.session.watch.strengthLeft')
        }}
      </span>
      <Button variant="outline" size="sm" :disabled="running" @click="remove(sent.id)">
        {{ t('trainingStatus.session.watch.remove') }}
      </Button>
    </div>
    <p v-if="message" class="text-body" role="status">{{ message }}</p>
  </div>
</template>
