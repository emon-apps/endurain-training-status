import { Chart } from 'chart.js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ChartRenderOptions } from '@/composables/useChartProvider'

import { setChartProvider, useChartProvider } from '@/composables/useChartProvider'
import {
  buildChartConfiguration,
  createChartJsChartProvider,
  DEFAULT_CHART_PALETTE,
} from '@/providers/chartJsChartProvider'

describe('buildChartConfiguration', () => {
  it('maps a line chart with smoothing and a flat translucent fill', () => {
    const config = buildChartConfiguration({
      kind: 'line',
      labels: ['a', 'b'],
      series: [{ label: 'Pace', data: [1, 2] }],
    })

    expect(config.type).toBe('line')
    expect(config.data.labels).toEqual(['a', 'b'])

    const dataset = config.data.datasets[0] as Record<string, unknown> | undefined
    expect(dataset?.label).toBe('Pace')
    expect(dataset?.data).toEqual([1, 2])
    expect(dataset?.fill).toBe(true)
    // Flat translucent fill (not a gradient), per the design system.
    expect(dataset?.backgroundColor).toBe('rgba(29, 158, 117, 0.15)')
    expect(dataset?.tension).toBe(0.3)
  })

  it('marks the point of a single-entry line series, which would otherwise draw nothing', () => {
    const config = buildChartConfiguration({
      kind: 'line',
      series: [
        { label: 'One', data: [4] },
        { label: 'Two', data: [4, 5] },
      ],
    })

    const datasets = config.data.datasets as unknown as Record<string, unknown>[]
    expect(datasets[0]?.pointRadius).toBeGreaterThan(0)
    expect(datasets[1]?.pointRadius).toBe(0)
  })

  it('fills the area for area charts while staying a line type', () => {
    const config = buildChartConfiguration({
      kind: 'area',
      series: [{ label: 'Elevation', data: [3] }],
    })

    expect(config.type).toBe('line')
    const dataset = config.data.datasets[0] as Record<string, unknown> | undefined
    expect(dataset?.fill).toBe(true)
  })

  it('maps bar charts to the bar type', () => {
    const config = buildChartConfiguration({
      kind: 'bar',
      series: [{ label: 'Count', data: [5] }],
    })

    expect(config.type).toBe('bar')
  })

  it('renders a dashed series as a dashed line overlay regardless of chart kind', () => {
    const config = buildChartConfiguration({
      kind: 'bar',
      series: [
        { label: 'Count', data: [1, 2] },
        { label: 'Target', data: [3, 3], dashed: true },
      ],
    })

    expect(config.type).toBe('bar')
    const datasets = config.data.datasets as unknown as Record<string, unknown>[]
    // The data series keeps the chart's bar geometry (no explicit per-dataset type).
    expect(datasets[0]?.type).toBeUndefined()
    // The dashed target is overlaid as a line with a dash pattern and no fill.
    expect(datasets[1]?.type).toBe('line')
    expect(datasets[1]?.borderDash).toEqual([6, 6])
    expect(datasets[1]?.fill).toBe(false)
    expect(datasets[1]?.pointRadius).toBe(0)
  })

  it('assigns palette colours by series index and honours explicit colours', () => {
    const config = buildChartConfiguration({
      kind: 'line',
      series: [
        { label: 'A', data: [1] },
        { label: 'B', data: [2], color: '#abcdef' },
      ],
    })

    const datasets = config.data.datasets as unknown as Record<string, unknown>[]
    expect(datasets[0]?.borderColor).toBe(DEFAULT_CHART_PALETTE[0])
    expect(datasets[1]?.borderColor).toBe('#abcdef')
  })

  it('defaults labels to an empty array when omitted', () => {
    const config = buildChartConfiguration({ kind: 'line', series: [] })
    expect(config.data.labels).toEqual([])
  })

  it('shows the legend only for multi-series charts', () => {
    const single = buildChartConfiguration({
      kind: 'line',
      series: [{ label: 'A', data: [1] }],
    })
    const multi = buildChartConfiguration({
      kind: 'line',
      series: [
        { label: 'A', data: [1] },
        { label: 'B', data: [2] },
      ],
    })

    expect(single.options?.plugins?.legend?.display).toBe(false)
    expect(multi.options?.plugins?.legend?.display).toBe(true)
  })

  it('applies the value formatter to y-axis ticks and inverts the axis when requested', () => {
    const config = buildChartConfiguration({
      kind: 'line',
      series: [{ label: 'HR', data: [1] }],
      valueFormat: (value) => `${value} bpm`,
      invertY: true,
    })

    const y = config.options?.scales?.y as Record<string, unknown> | undefined
    expect(y?.reverse).toBe(true)
    const ticks = y?.ticks as { callback?: (value: number) => string } | undefined
    expect(ticks?.callback?.(120)).toBe('120 bpm')
  })

  it('appends the x-axis unit to the tooltip title', () => {
    const config = buildChartConfiguration({
      kind: 'line',
      series: [{ label: 'HR', data: [1] }],
      labels: ['0.7'],
      xUnit: 'km',
    })
    const tooltip = config.options?.plugins?.tooltip as
      { callbacks?: { title?: (items: { label: string }[]) => string } } | undefined
    expect(tooltip?.callbacks?.title?.([{ label: '0.7' }])).toBe('0.7 km')
  })

  it('keeps the fill under the curve on a reversed axis', () => {
    const inverted = buildChartConfiguration({
      kind: 'line',
      series: [{ label: 'Pace', data: [300, 310] }],
      invertY: true,
    })
    const upright = buildChartConfiguration({
      kind: 'line',
      series: [{ label: 'HR', data: [140, 150] }],
    })

    expect((inverted.data.datasets[0] as Record<string, unknown> | undefined)?.fill).toBe('start')
    expect((upright.data.datasets[0] as Record<string, unknown> | undefined)?.fill).toBe(true)
  })

  it('bounds the y-axis when asked, without a tick at the bound', () => {
    const config = buildChartConfiguration({
      kind: 'line',
      series: [{ label: 'Pace', data: [300, 310] }],
      valueFormat: (value) => `${value} s`,
      yBounds: { max: 420 },
    })

    const y = config.options?.scales?.y as Record<string, unknown> | undefined
    expect(y?.max).toBe(420)
    expect(y?.min).toBeUndefined()
    const ticks = y?.ticks as { callback?: (value: number) => string; includeBounds?: boolean }
    expect(ticks.includeBounds).toBe(false)
    expect(ticks.callback?.(300)).toBe('300 s')
  })

  it('adds no bound and no tick option to a chart without bounds', () => {
    const config = buildChartConfiguration({
      kind: 'line',
      series: [{ label: 'HR', data: [1] }],
      valueFormat: (value) => `${value} bpm`,
    })

    const y = config.options?.scales?.y as Record<string, unknown> | undefined
    expect(Object.keys(y ?? {}).sort()).toEqual(['display', 'reverse', 'ticks'])
    expect(Object.keys((y?.ticks as object | undefined) ?? {})).toEqual(['callback'])
  })

  it('leaves the y-axis upright without explicit options', () => {
    const config = buildChartConfiguration({ kind: 'line', series: [{ label: 'A', data: [1] }] })
    const y = config.options?.scales?.y as Record<string, unknown> | undefined
    expect(y?.reverse).toBe(false)
  })

  it('adds pan/zoom config when zoom is enabled and omits it otherwise', () => {
    const zoomed = buildChartConfiguration({
      kind: 'line',
      series: [{ label: 'HR', data: [1] }],
      zoom: true,
    })
    const zoom = zoomed.options?.plugins?.zoom as
      | {
          pan?: { enabled?: boolean; modifierKey?: string }
          zoom?: { drag?: { enabled?: boolean } }
        }
      | undefined
    expect(zoom?.pan?.enabled).toBe(true)
    // Dragging selects a zone, so a mouse pans with Shift.
    expect(zoom?.zoom?.drag?.enabled).toBe(true)
    expect(zoom?.pan?.modifierKey).toBe('shift')

    const plain = buildChartConfiguration({ kind: 'line', series: [{ label: 'A', data: [1] }] })
    expect(plain.options?.plugins?.zoom).toBeUndefined()
  })
})

describe('bands and window', () => {
  it('passes the bands to the shading plugin and opens on the given window', () => {
    const config = buildChartConfiguration({
      kind: 'line',
      series: [{ label: 'HR', data: [1, 2, 3, 4] }],
      zoom: true,
      bands: [{ from: 1, to: 2 }],
      window: { from: 1, to: 3 },
    })
    const plugins = config.options?.plugins as Record<string, unknown> | undefined
    expect(plugins?.spanBands).toEqual({ bands: [{ from: 1, to: 2 }] })
    expect(config.options?.scales?.x).toMatchObject({ min: 1, max: 3 })
  })

  it('shows everything without a window', () => {
    const config = buildChartConfiguration({
      kind: 'line',
      series: [{ label: 'HR', data: [1, 2] }],
      zoom: true,
    })
    expect(config.options?.scales?.x?.min).toBeUndefined()
  })
})

describe('createChartJsChartProvider', () => {
  it('names the provider and registers as available behind the seam', () => {
    const provider = createChartJsChartProvider()
    expect(provider.name).toBe('chartjs')

    setChartProvider(provider)
    const { provider: active, isAvailable } = useChartProvider()
    expect(active.name).toBe('chartjs')
    expect(isAvailable).toBe(true)
  })
})

describe('the mounted chart', () => {
  /** A 2D context that draws nothing, enough for Chart.js to lay out its scales under jsdom. */
  function silentContext(canvas: HTMLCanvasElement): CanvasRenderingContext2D {
    const state: Record<string | symbol, unknown> = {}
    return new Proxy(state, {
      get: (target, key) => {
        if (key === 'canvas') {
          return canvas
        }
        if (key === 'measureText') {
          return () => ({ width: 10 })
        }
        return key in target ? target[key] : () => undefined
      },
      set: (target, key, value) => {
        target[key] = value
        return true
      },
    }) as unknown as CanvasRenderingContext2D
  }

  beforeEach(() => {
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe(): void {}
        unobserve(): void {}
        disconnect(): void {}
      },
    )
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(function (
      this: HTMLCanvasElement,
    ) {
      return silentContext(this)
    } as unknown as HTMLCanvasElement['getContext'])
  })

  afterEach(() => {
    document.body.replaceChildren()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  // Fabricated: a run at 300 s/km with a stop at 900 in the middle.
  const paces = [300, 310, 305, 900, 900, 300, 310, 305, 300, 310]
  const render = (extra: Partial<ChartRenderOptions>): ChartRenderOptions => ({
    kind: 'line',
    series: [{ label: 'Pace', data: paces }],
    labels: paces.map((_, i) => String(i)),
    invertY: true,
    zoom: true,
    ...extra,
  })

  function mountChart(options: ChartRenderOptions) {
    const target = document.createElement('div')
    document.body.append(target)
    const instance = createChartJsChartProvider().mount(target, options)
    const scale = (id: 'x' | 'y') => {
      const canvas = target.querySelector('canvas')
      const found = canvas ? Chart.getChart(canvas)?.scales[id] : undefined
      if (!found) {
        throw new Error(`no ${id} scale`)
      }
      return found
    }
    return { instance, x: () => scale('x'), y: () => scale('y') }
  }

  it('carries the y bounds on an update, and clears them', () => {
    const { instance, y } = mountChart(render({}))
    expect(y().max).toBeGreaterThanOrEqual(900)

    instance.update(render({ yBounds: { max: 400 } }))
    expect(y().max).toBe(400)

    instance.update(render({}))
    expect(y().max).toBeGreaterThanOrEqual(900)
  })

  it('takes the bounds of the window back once the zoom is reset', () => {
    const { instance, y, x } = mountChart(render({ yBounds: { max: 400 } }))

    instance.update(render({ yBounds: { max: 900 }, window: { from: 2, to: 5 } }))
    expect([x().min, x().max]).toEqual([2, 5])
    expect(y().max).toBe(900)

    instance.update(render({ yBounds: { max: 450 }, window: null }))
    expect([x().min, x().max]).toEqual([0, 9])
    expect(y().max).toBe(450)
  })
})
