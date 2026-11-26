/**
 * Warms the cache with what is wanted offline. Calls upstream's own service
 * functions so the URLs are exactly the ones the pages ask for.
 */
import { readMeta, writeMeta } from './cache'
import { HttpError, OfflineError, isReachable } from './net'
import { whenIdle } from './reads'
import { getSession } from './session'
import { syncState } from './state'

const LIST_PAGES = 3
const DETAILED_ACTIVITIES = 30
const PAUSE_MS = 120
const MIN_INTERVAL_MS = 30 * 60_000
const WARMED_KEY = 'warmed-activities'

type Task = () => Promise<unknown>

let running: Promise<void> | null = null
let lastRunAt = 0

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/** One request at a time, with a pause: the server is a small home machine. */
async function drain(tasks: Task[]): Promise<boolean> {
  const total = (syncState.prefetch?.total ?? 0) + tasks.length
  syncState.prefetch = { done: syncState.prefetch?.done ?? 0, total }
  let complete = true
  for (const task of tasks) {
    if (syncState.reachable === false || !getSession()) return false
    try {
      await task()
    } catch (error) {
      // a clear "no" from the server (404 on a page that does not exist) is an
      // answer; a timeout or a server error means this one is still missing
      const answered =
        error instanceof HttpError && !(error instanceof OfflineError) && error.status < 500
      if (!answered) complete = false
    }
    await whenIdle()
    if (syncState.prefetch) syncState.prefetch.done += 1
    await pause(PAUSE_MS)
  }
  return complete
}

async function run(): Promise<void> {
  const [
    profile,
    settings,
    training,
    activities,
    media,
    owner,
    health,
    gears,
    gearComponents,
    gearActivities,
    goals,
    notifications,
  ] = await Promise.all([
    import('@/features/auth/services/profile'),
    import('@/features/config/services/serverSettings'),
    import('@/features/trainingStatus/services/trainingStatus'),
    import('@/features/activities/services/activities'),
    import('@/features/activities/services/activityMedia'),
    import('@/features/activities/services/activityOwner'),
    import('@/features/health/services/health'),
    import('@/features/gears/services/gears'),
    import('@/features/gears/services/gearComponents'),
    import('@/features/gears/services/gearActivities'),
    import('@/features/goals/services/goals'),
    import('@/features/notifications/services/notifications'),
  ])
  const { DEFAULT_FEED_PAGE_SIZE } = await import('@/features/home/composables/useHome')

  const user = await profile.fetchCurrentUser()
  const perPage = (await settings.fetchPublicServerSettings()).num_records_per_page
  await whenIdle()

  // first what the home and training pages show
  const feed: Awaited<ReturnType<typeof activities.fetchUserActivities>> = []
  await drain([
    () => training.fetchTrainingStatus(),
    () => activities.fetchActivityStats(user.id, 'week'),
    () => activities.fetchActivityStats(user.id, 'month'),
    () => activities.fetchUserThisMonthActivityCount(user.id),
    () => goals.fetchGoalResults(),
    () => notifications.fetchNotifications({ page: 1, numRecords: perPage }),
    () => owner.fetchActivityOwner(user.id, true),
    () => activities.fetchUserActivityTypeMap(),
    () =>
      activities.fetchUserActivitiesPage({
        userId: user.id,
        page: 1,
        numRecords: perPage,
        filters: { type: null, startDate: null, endDate: null, nameSearch: null },
        sortBy: 'start_time',
        sortOrder: 'desc',
      }),
    ...Array.from({ length: LIST_PAGES }, (_, index) => async () => {
      feed.push(
        ...(await activities.fetchUserActivities(user.id, index + 1, DEFAULT_FEED_PAGE_SIZE)),
      )
    }),
  ])

  // health and gear are small
  const list = { page: 1, numRecords: perPage }
  const gearIds: number[] = []
  await drain([
    () => health.fetchHealthDashboard(),
    () => health.fetchHealthTargets(),
    () => health.fetchSleepEntries({ ...list, interval: 'last_7_days' }),
    () => health.fetchWeightEntries({ ...list, interval: 'last_7_days' }),
    () => health.fetchRhrEntries({ ...list, interval: 'last_7_days' }),
    () => health.fetchStepsEntries({ ...list, interval: 'last_7_days' }),
    () => health.fetchSleepEntries({ ...list, interval: 'last_30_days' }),
    () => health.fetchWeightEntries({ ...list, interval: 'last_30_days' }),
    () => gearComponents.fetchGearComponentTypes(),
    async () => {
      const page = await gears.fetchGears({ ...list, showInactive: false })
      gearIds.push(...page.records.map((gear) => gear.id))
    },
  ])
  await drain(
    gearIds.slice(0, 12).flatMap((id) => [
      () => gears.fetchGearById(id),
      () => gearComponents.fetchGearComponents(id),
      () => gearActivities.fetchGearActivities(id, list),
    ]),
  )

  // then the heavy part: detail, streams and laps of the latest activities.
  // An activity fetched once is not downloaded again; opening it refreshes it.
  const context = { authenticated: true }
  const warmed = new Set((await readMeta<number[]>(WARMED_KEY)) ?? [])
  for (const activity of feed.slice(0, DETAILED_ACTIVITIES)) {
    if (warmed.has(activity.id)) continue
    const complete = await drain([
      () => activities.fetchActivity(activity.id, context),
      () => activities.fetchActivityStreams(activity.id, context),
      () => activities.fetchActivityLaps(activity.id, context),
      () => activities.fetchActivityWorkoutSteps(activity.id, context),
      () => activities.fetchActivitySets(activity.id, context),
      () => media.fetchActivityMedia(activity.id),
      () => training.fetchActivityDetail(activity.id),
      () => training.fetchLapLabels(activity.id),
    ])
    if (syncState.reachable !== true || !getSession()) return
    if (!complete) continue
    warmed.add(activity.id)
    await writeMeta(WARMED_KEY, [...warmed].slice(-300))
  }
}

/** Starts a prefetch unless one ran recently. `force` is the manual button. */
export function prefetchOffline(force = false): Promise<void> {
  if (running) return running
  if (!force && Date.now() - lastRunAt < MIN_INTERVAL_MS) return Promise.resolve()
  running = (async () => {
    if (!getSession() || !(await isReachable())) return
    lastRunAt = Date.now()
    try {
      await run()
    } catch {
      // unreachable or signed out half way: the next reconnect tries again
    }
  })().finally(() => {
    syncState.prefetch = null
    running = null
  })
  return running
}
