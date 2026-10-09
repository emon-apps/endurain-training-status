import { describe, expect, it } from 'vitest'

import gaugesSource from '@/features/trainingStatus/components/BalanceGauges.vue?raw'
import verdictsSource from '@/features/trainingStatus/utils/verdicts.ts?raw'

import type { DataFlag, StatusLabel } from '@/features/trainingStatus/types'

import { flagLabels } from '@/features/trainingStatus/utils/flags'
import {
  formatPaceKm,
  formatPercent,
  formatPredicted,
  formatSeconds,
} from '@/features/trainingStatus/utils/format'

import { reasonParams, statusTone } from '@/features/trainingStatus/utils/verdicts'

function status(fields: Partial<StatusLabel>): StatusLabel {
  return {
    code: 'productive',
    reasons: [],
    confidence: 'high',
    caution: false,
    tone: 'ok',
    ...fields,
  }
}

describe('training status display helpers', () => {
  it('keeps the everyday colour of a status until the engine raises the tone', () => {
    expect(statusTone(status({}))).toBe('good')
    expect(statusTone(status({ code: 'maintaining' }))).toBe('neutral')
    expect(statusTone(status({ tone: 'watch', caution: true }))).toBe('warn')
    expect(statusTone(status({ code: 'possible_illness', tone: 'alert' }))).toBe('alert')
  })

  it('quotes in a reason only the figures the engine sent', () => {
    const rules = {
      load_high: 0.25,
      load_low: 0.25,
      load_very_low: 0.3,
      very_low_days: 14,
      trend_up: 0.05,
      trend_down: 0.1,
      idle_days: 14,
      break_days: 10,
      hold_days: 3,
      sleep_deficit_minutes: 30,
      fatigue_high: 4,
    }
    const basis = { day: '2026-10-04', long_change: -0.12, short_ratio: 1.41 }
    const label = status({ rules, basis })
    expect(reasonParams(label, 'sleep_below_usual')).toEqual({ minutes: 30 })
    expect(reasonParams(label, 'after_break')).toEqual({ days: 10 })
    expect(reasonParams(label, 'status_held')).toEqual({ days: 3 })
    expect(String(reasonParams(label, 'load_falling').percent)).toContain('12')
    expect(String(reasonParams(label, 'load_above_usual').percent)).toContain('41')
    expect(reasonParams(label, 'hrv_outside_range')).toEqual({})
    expect(reasonParams(status({ rules }), 'load_rising')).toEqual({})
    expect(reasonParams(status({}), 'load_rising')).toEqual({})
  })

  it('labels the data faults it is given, without filtering them again', () => {
    const flags: DataFlag[] = [
      { channel: 'speed', name: 'stride', seconds: 265 },
      { channel: 'hr', name: 'spike', seconds: 25 },
    ]
    const seen: string[] = []
    const labels = flagLabels(flags, (key, named) => {
      seen.push(key)
      return String(named.time)
    })
    expect(seen).toEqual([
      'trainingStatus.data.flags.speed.stride',
      'trainingStatus.data.flags.hr.spike',
    ])
    expect(labels).toEqual(['4\u00a0min', '25\u00a0s'])
  })

  it('writes short stretches in seconds, then minutes and seconds', () => {
    expect(formatSeconds(45)).toBe('45\u00a0s')
    expect(formatSeconds(65)).toBe('1\u00a0min\u00a005')
    expect(formatSeconds(600)).toBe('10\u00a0min\u00a000')
  })

  it('writes a predicted time no finer than it is known', () => {
    expect(formatPredicted(10760, 'marathon')).toBe('2\u00a0h\u00a059')
    expect(formatPredicted(4893, 'half')).toBe('1\u00a0h\u00a022')
    expect(formatPredicted(1073, '5k')).toBe('17:55')
    expect(formatPredicted(2227, '10k')).toBe('37:05')
  })

  it('keeps a figure and its unit on one line', () => {
    expect(formatPaceKm(228)).toBe('3:48\u00a0/km')
    expect(formatPercent(0.62)).toMatch(/^62\u00a0%$/)
  })
})

/** Numbers written in a source, comments and strings left out. */
function literals(source: string): string[] {
  const code = source
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/\/\/.*$/gm, '')
    .replace(/'[^'\n]*'|"[^"\n]*"/g, "''")
    .replace(/`(?:[^`$]|\$(?!\{))*`/g, "''")
  return [...new Set(code.match(/(?<![\w.])\d+(?:\.\d+)?\b/g) ?? [])].sort()
}

describe('training status screens hold no rule of their own', () => {
  it('judges nothing by a figure in the verdict helpers', () => {
    // 1 only turns a ratio into a change
    expect(literals(verdictsSource)).toEqual(['1'])
  })

  it('keeps to drawing figures in the balance gauges', () => {
    const script = gaugesSource.slice(0, gaugesSource.indexOf('</script>'))
    // percent scale, mid-bar mark and the margins that keep a marker inside its bar
    expect(literals(script)).toEqual(['100', '2', '50', '98'])
  })

  it('spots a threshold slipped into a source', () => {
    expect(literals("if (share > 0.8) return 'x1' // 42\nconst a = b[0] + `n${c + 7}`")).toEqual([
      '0',
      '0.8',
      '7',
    ])
  })
})
