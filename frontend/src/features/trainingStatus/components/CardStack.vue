<script setup lang="ts">
import { computed, useTemplateRef } from 'vue'

import type { CardScreen } from '@/features/trainingStatus/cardOrigins'

import { useCardDrag } from '@/features/trainingStatus/composables/useCardDrag'
import { useCardOrderStore } from '@/features/trainingStatus/stores/cardOrder'

const props = defineProps<{ screen: CardScreen }>()

const store = useCardOrderStore()
const order = computed(() => store.orderOf(props.screen))
const stack = useTemplateRef<HTMLElement>('stack')
useCardDrag(stack, (key, before) => store.drop(props.screen, key, before))
</script>

<!--
  One slot per key of the screen's origin list. Each slot's root carries `data-card-key` with that
  key and its own `v-if`, so a block with nothing to show leaves no element and takes no gap.
-->
<template>
  <div ref="stack" class="flex min-w-0 flex-col gap-3">
    <template v-for="key in order" :key="key">
      <slot :name="key" />
    </template>
  </div>
</template>
