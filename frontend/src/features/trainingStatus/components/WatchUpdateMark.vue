<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Watch } from '@lucide/vue'

const { t } = useI18n()
</script>

<template>
  <span class="flex shrink-0 text-muted-foreground" data-test="watch-update">
    <Watch class="size-4" aria-hidden="true" />
    <span class="sr-only">{{ t('trainingStatus.session.watch.toUpdate') }}</span>
  </span>
</template>
