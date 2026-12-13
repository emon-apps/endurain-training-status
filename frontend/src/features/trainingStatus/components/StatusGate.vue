<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Gauge, Loader } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { ErrorState } from '@/components/ui/error-state'
import { Skeleton } from '@/components/ui/skeleton'
import SubPageHeader from '@/features/trainingStatus/components/SubPageHeader.vue'
import WelcomeQuestions from '@/features/trainingStatus/components/WelcomeQuestions.vue'
import { useTrainingStatusQuery } from '@/features/trainingStatus/composables/useTrainingStatus'
import { hasStatus } from '@/features/trainingStatus/utils/verdicts'

defineProps<{ title: string; subtitle?: string; subPage?: boolean; welcome?: boolean }>()

const { t } = useI18n()
const query = useTrainingStatusQuery()
const data = computed(() => query.data.value)
const ready = computed(() => hasStatus(data.value))
const pending = computed(() => data.value?.activities_pending ?? 0)
</script>

<template>
  <section class="flex min-w-0 flex-col gap-3">
    <header class="flex flex-col gap-1">
      <div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <SubPageHeader v-if="subPage" :title="title" />
        <h2 v-else class="sr-only text-section-heading lg:not-sr-only lg:text-page-title">
          {{ title }}
        </h2>
        <slot name="header-action" />
      </div>
      <p v-if="subtitle" class="hidden text-body lg:block">{{ subtitle }}</p>
    </header>

    <WelcomeQuestions v-if="welcome" />
    <!-- shown in every state of the status, which stays readable below it -->
    <slot name="always" />

    <Card v-if="pending > 0" padding="sm" class="flex items-center gap-2 text-hint">
      <Loader class="size-4 shrink-0 animate-spin" aria-hidden="true" />
      <span>
        {{
          t('trainingStatus.pending', {
            done: (data?.activities_total ?? 0) - pending,
            total: data?.activities_total ?? 0,
          })
        }}
      </span>
    </Card>

    <div v-if="query.isPending.value" class="flex flex-col gap-3" aria-busy="true">
      <Skeleton class="h-28 w-full" />
      <Skeleton class="h-64 w-full" />
    </div>
    <ErrorState
      v-else-if="query.isError.value"
      :title="t('trainingStatus.error.title')"
      :description="t('trainingStatus.error.description')"
      @retry="query.refetch()"
    >
      <template #action="{ retry }">
        <Button variant="outline" @click="retry">{{ t('trainingStatus.error.retry') }}</Button>
      </template>
    </ErrorState>
    <Card v-else-if="!ready && pending > 0" class="text-body">
      {{ t('trainingStatus.analysing') }}
    </Card>
    <EmptyState
      v-else-if="!ready"
      :title="t('trainingStatus.empty.title')"
      :description="t('trainingStatus.empty.description')"
      variant="first-time"
    >
      <template #icon>
        <Gauge class="size-8" aria-hidden="true" />
      </template>
    </EmptyState>
    <slot v-else :data="data!" />
  </section>
</template>
