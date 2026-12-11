<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Watch } from '@lucide/vue'

import type { WorkoutKind } from '@/features/integrations/types'

import { Button } from '@/components/ui/button'
import { useWatchActions, useWatchSends } from '@/features/trainingStatus/composables/useWatchSends'
import { pageWatch } from '@/features/trainingStatus/utils/watch'

// Shown only where the plan gives that day a session of that kind to send.
const props = defineProps<{ date: string; kind: WorkoutKind }>()

const { t } = useI18n()
const sends = useWatchSends()
const { send, remove, running, message } = useWatchActions()
const shown = computed(() => pageWatch(sends.value, props.date, props.kind))

function removeSent() {
  const sent = shown.value.sent
  if (sent) remove(sent.id)
}
</script>

<template>
  <div class="flex flex-col gap-2">
    <p
      v-if="shown.look !== 'send'"
      class="flex items-center gap-2 text-item-title"
      data-test="watch-state"
    >
      <Watch class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      {{
        shown.look === 'current'
          ? t('trainingStatus.session.watch.onWatch')
          : t('trainingStatus.session.watch.changed')
      }}
    </p>
    <div class="flex flex-wrap gap-2">
      <Button
        v-if="shown.look !== 'current'"
        :disabled="running"
        @click="send(props.date, props.kind)"
      >
        <Watch class="size-4" aria-hidden="true" />
        {{
          shown.look === 'outdated'
            ? t('trainingStatus.session.watch.update')
            : t('trainingStatus.session.watch.send')
        }}
      </Button>
      <Button v-if="shown.sent" variant="outline" :disabled="running" @click="removeSent">
        {{ t('trainingStatus.session.watch.remove') }}
      </Button>
    </div>
    <p v-if="message" class="text-body" role="status">{{ message }}</p>
  </div>
</template>
