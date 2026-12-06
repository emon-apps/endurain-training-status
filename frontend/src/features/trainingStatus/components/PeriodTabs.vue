<script setup lang="ts" generic="K extends string">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'

const props = defineProps<{ ranges: Readonly<Record<K, number>> }>()
const range = defineModel<K>({ required: true })

const { t } = useI18n()

const keys = computed(() => Object.keys(props.ranges) as K[])
const tab = computed<string>({
  get: () => range.value,
  set: (value) => {
    const key = keys.value.find((k) => k === value)
    if (key) range.value = key
  },
})
</script>

<template>
  <Tabs v-model="tab" class="shrink-0">
    <TabsList :aria-label="t('trainingStatus.range.label')">
      <TabsTrigger
        v-for="key in keys"
        :key="key"
        :value="key"
        :aria-label="t(`trainingStatus.range.${key}`)"
      >
        {{ t(`trainingStatus.range.short.${key}`) }}
      </TabsTrigger>
    </TabsList>
  </Tabs>
</template>
