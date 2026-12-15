import type { PlanningWeek } from '@/features/trainingStatus/types'

import { parseIsoDateQuery } from '@/composables/useRouteQuery'
import { SWIPE_SLOP } from '@/features/trainingStatus/utils/swipe'
import { addDays } from '@/features/trainingStatus/utils/weeks'

/** Beyond this many weeks the chart names two segments alone, and the blocks of the cycle still to come merge. */
export const FAR_WEEKS = 30

export type PlanningMetric = 'km' | 'load'

/** The phases drawn as segments of their own; the race week joins the taper. */
export type NamedPhase = 'lead' | 'specific' | 'taper' | 'recovery'
const NAMED_PHASES: readonly string[] = ['lead', 'specific', 'taper', 'recovery']

/**
 * Weeks in a row drawn as one stretch under the chart, from `first`, `count` long.
 * @property kind `block` a block of the cycle, `phase` a phase toward the race, `race` the race week with no taper
 * before it, `general` the blocks of the cycle still to come before a far race.
 */
export interface PlanningSegment {
  kind: 'block' | 'phase' | 'race' | 'general'
  block: PlanningWeek['block']
  phase: PlanningWeek['phase']
  first: number
  count: number
}

function blockStart(week: PlanningWeek): string {
  return addDays(week.start_date, -7 * (week.block_week - 1))
}

export function isNamedPhase(phase: PlanningWeek['phase']): phase is NamedPhase {
  return phase != null && NAMED_PHASES.includes(phase)
}

function kindOf(phase: PlanningWeek['phase']): PlanningSegment['kind'] {
  if (phase === 'race') return 'race'
  return isNamedPhase(phase) ? 'phase' : 'block'
}

/** Whether `week` carries on the segment `last`, whose last week is `before`. */
function carriesOn(last: PlanningSegment, before: PlanningWeek, week: PlanningWeek): boolean {
  if (week.phase === 'race') return last.kind === 'phase' && last.phase === 'taper'
  if (isNamedPhase(week.phase)) return last.kind === 'phase' && last.phase === week.phase
  const sameStart = blockStart(before) === blockStart(week)
  return last.kind === 'block' && last.block === week.block && sameStart
}

/**
 * The segments under the planning chart. A phase joins its weeks; the race week joins the taper. Otherwise a block
 * joins the weeks of the same quality that started on the same Monday: two blocks of a quality in a row stay two.
 * Beyond `FAR_WEEKS`, the blocks that start after `current` merge into one.
 */
export function planningSegments(weeks: PlanningWeek[], current: string): PlanningSegment[] {
  const segments: PlanningSegment[] = []
  weeks.forEach((week, i) => {
    const last = segments[segments.length - 1]
    const before = weeks[i - 1]
    if (last && before && carriesOn(last, before, week)) {
      last.count += 1
      return
    }
    const { block, phase } = week
    segments.push({ kind: kindOf(phase), block, phase, first: i, count: 1 })
  })
  if (weeks.length <= FAR_WEEKS) return segments
  return segments.reduce<PlanningSegment[]>((merged, segment) => {
    const ahead = segment.kind === 'block' && weeks[segment.first]!.start_date > current
    const last = merged[merged.length - 1]
    if (ahead && last?.kind === 'general') {
      last.count += segment.count
    } else {
      merged.push(ahead ? { ...segment, kind: 'general' } : segment)
    }
    return merged
  }, [])
}

/** The segment holding the week at `index`; -1 when none does. */
export function segmentAt(segments: PlanningSegment[], index: number): number {
  return segments.findIndex((s) => index >= s.first && index < s.first + s.count)
}

/** The weeks of `segment` its row of the Blocks card reads a range from: neither a paused week nor the race week. */
function rangeWeeks(weeks: PlanningWeek[], segment: PlanningSegment): PlanningWeek[] {
  return weeks
    .slice(segment.first, segment.first + segment.count)
    .filter((w) => !w.is_paused && w.race == null && w.phase !== 'race')
}

/**
 * The lowest and the highest week of `segment` in `metric`, a week before `current` by what was run and any other by
 * what is planned; null when no week gives a figure.
 */
export function segmentRange(
  weeks: PlanningWeek[],
  segment: PlanningSegment,
  metric: PlanningMetric,
  current: string,
): { low: number; high: number } | null {
  const values = rangeWeeks(weeks, segment)
    .map((w) => {
      const finished = w.start_date < current
      if (metric === 'km') return finished ? w.done_km : w.planned_km
      return finished ? w.done_load : w.planned_load
    })
    .filter((v): v is number => v != null)
  if (!values.length) return null
  return { low: Math.min(...values), high: Math.max(...values) }
}

/** The longest long run planned in `segment`; null when none is. */
export function segmentLongRun(weeks: PlanningWeek[], segment: PlanningSegment): number | null {
  const runs = rangeWeeks(weeks, segment)
    .map((w) => w.long_km)
    .filter((km): km is number => km != null && km > 0)
  return runs.length ? Math.max(...runs) : null
}

/**
 * The days whose sessions run a row of the Blocks card lists: from the first Monday of `segment` to its last Sunday,
 * cut at the Sunday of `current`; null for a segment that starts after this week, which has none run.
 */
export function segmentSessionDays(
  weeks: PlanningWeek[],
  segment: PlanningSegment,
  current: string,
): { start: string; end: string } | null {
  const start = weeks[segment.first]!.start_date
  if (start > current) return null
  const last = weeks[segment.first + segment.count - 1]!.start_date
  return { start, end: addDays(last < current ? last : current, 6) }
}

/**
 * What a finger down on the chart is doing, from how far it moved: `null` while it has not moved past `SWIPE_SLOP`,
 * which a tap does not; `slide` once mostly sideways; `scroll` once mostly up or down, left to the browser.
 */
export function touchIntent(dx: number, dy: number): 'slide' | 'scroll' | null {
  if (Math.max(Math.abs(dx), Math.abs(dy)) < SWIPE_SLOP) return null
  return Math.abs(dx) > Math.abs(dy) ? 'slide' : 'scroll'
}

/** The column under `x`, of `count` columns spread over `width` from `left`, held to the first and the last. */
export function columnAt(x: number, left: number, width: number, count: number): number {
  if (width <= 0 || count <= 0) return 0
  const column = Math.floor(((x - left) / width) * count)
  return Math.min(count - 1, Math.max(0, column))
}

/** The week `?week=` asks for, when it is the Monday of one of `weeks`; otherwise the week of `current`. */
export function planningWeekIndex(raw: unknown, weeks: PlanningWeek[], current: string): number {
  const asked = parseIsoDateQuery(raw)
  const found = asked ? weeks.findIndex((w) => w.start_date === asked) : -1
  if (found >= 0) return found
  return Math.max(
    0,
    weeks.findIndex((w) => w.start_date === current),
  )
}

/**
 * A column of the planning chart.
 * @property height Share of the tallest column, 0 for a paused week.
 * @property planned Share of the column the plan fills, null without a plan.
 * @property done Share of the column run, null before it is run.
 * @property surplus Whether more was run than planned: the run above `planned` is drawn apart.
 * @property race Share of the column the race fills, at its top.
 * @property figure The figure written over the column, null where none is.
 * @property figureDone Whether `figure` is what was run rather than what is planned.
 */
export interface PlanningColumn {
  start: string
  height: number
  planned: number | null
  done: number | null
  surplus: boolean
  race: number
  figure: number | null
  figureDone: boolean
}

/** Beyond this many columns, the figure stands only on this week, the highest and the race. */
const FIGURED: Record<PlanningMetric, number> = { km: 20, load: 12 }

/** The columns of the chart in `metric`: what was run before `current`, what is planned from it on. */
export function planningColumns(
  weeks: PlanningWeek[],
  metric: PlanningMetric,
  current: string,
): PlanningColumn[] {
  const read = weeks.map((w) => {
    const planned = metric === 'km' ? w.planned_km : w.planned_load
    const done = metric === 'km' ? w.done_km : w.done_load
    return { planned, done, value: w.is_paused ? 0 : Math.max(planned ?? 0, done ?? 0) }
  })
  const top = Math.max(0, ...read.map((r) => r.value))
  const all = weeks.length <= FIGURED[metric]
  return weeks.map((w, i) => {
    const { planned, done, value } = read[i]!
    const race = w.race?.[metric] ?? 0
    const figureDone = w.start_date < current || planned == null
    const highest = top > 0 && value === top
    const figured = all || w.start_date === current || w.race != null || highest
    const empty = w.is_paused || value <= 0
    const shown = figureDone ? done : planned
    return {
      start: w.start_date,
      height: empty ? 0 : value / top,
      planned: empty || planned == null ? null : planned / value,
      done: empty || done == null ? null : done / value,
      surplus: !empty && planned != null && done != null && done > planned,
      race: empty ? 0 : Math.min(1, race / value),
      figure: w.is_paused || !figured ? null : shown,
      figureDone: !w.is_paused && figureDone,
    }
  })
}
