<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { ArrowLeft } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import { useMarkedTab } from '@/features/trainingStatus/composables/useMarkedTab'

defineProps<{ title?: string }>()

const { t } = useI18n()
const router = useRouter()
const tab = useMarkedTab()

// A page opened first, from a typed address or a reload, has nothing in the app to go back to.
function back(): void {
  if (window.history.state?.back) router.back()
  else if (tab.value) void router.push({ name: tab.value.name })
}
</script>

<template>
  <div class="flex items-center gap-1">
    <Button
      variant="ghost"
      size="icon-sm"
      class="-ms-2"
      :aria-label="t('trainingStatus.nav.back')"
      @click="back"
    >
      <ArrowLeft class="size-5" aria-hidden="true" />
    </Button>
    <h2 v-if="title" class="text-section-heading lg:text-page-title">{{ title }}</h2>
  </div>
</template>
