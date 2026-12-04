import { ref } from 'vue'
import { defineStore } from 'pinia'

/** The last tab shown while the reader stays in the module, `null` once they leave it. */
export const useTrainingStatusTabStore = defineStore('trainingStatusTab', () => {
  const openedFrom = ref<string | null>(null)
  return { openedFrom }
})
