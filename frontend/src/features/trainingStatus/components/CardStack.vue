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
  Under a finger no text of the stack selects, so a long press meant to lift a card selects nothing;
  a mouse never lifts a card and keeps its selection, hence `pointer-coarse:`. A field gets its
  selection back: WebKit inherits `-webkit-user-select: none` into an input and refuses it the caret.
-->
<template>
  <div
    ref="stack"
    class="flex min-w-0 flex-col gap-3 pointer-coarse:select-none pointer-coarse:[-webkit-touch-callout:none] pointer-coarse:[&_:is(input,textarea)]:select-text"
  >
    <template v-for="key in order" :key="key">
      <slot :name="key" />
    </template>
  </div>
</template>
