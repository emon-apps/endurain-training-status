import { computed } from 'vue'
import { useRoute } from 'vue-router'

import { useTrainingStatusTabStore } from '@/features/trainingStatus/stores/trainingStatusTab'
import { trainingStatusTabFor } from '@/features/trainingStatus/trainingStatusNav'

/** The tab marked for the route shown. */
export function useMarkedTab() {
  const route = useRoute()
  const tabs = useTrainingStatusTabStore()
  return computed(() => trainingStatusTabFor(route.name, tabs.openedFrom))
}
