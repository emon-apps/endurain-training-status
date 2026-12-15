/**
 * Concrete Chart.js implementation of the {@link ChartProvider} seam. Registered
 * during bootstrap so Activity and Home surfaces can render metric charts. Kept
 * behind the seam so minimal builds can omit Chart.js entirely.
 *
 * The pure {@link buildChartConfiguration} helper is exported so the seam →
 * Chart.js translation can be unit-tested without a canvas.
 */
import {
  Chart,
  registerables,
  type ChartConfiguration,
  type ChartDataset,
  type ChartType,
  type Plugin,
} from 'chart.js'
import zoomPlugin from 'chartjs-plugin-zoom'

import type {
  ChartInstance,
  ChartProvider,
  ChartRenderOptions,
  ChartSpan,
} from '@/composables/useChartProvider'
import { numberLocale } from '@/utils/formatNumber'

/** Neutral tint that reads on light and dark surfaces alike. */
const BAND_FILL = 'rgba(128, 128, 128, 0.18)'

/** Shades the stretches listed in `options.plugins.spanBands.bands` behind the series. */
const bandsPlugin: Plugin<ChartType, { bands?: ChartSpan[] }> = {
  id: 'spanBands',
  beforeDatasetsDraw(chart, _args, options) {
    const x = chart.scales.x
    const { top, bottom, left, right } = chart.chartArea
    if (!x || !options.bands?.length) {
      return
    }
    chart.ctx.save()
    chart.ctx.fillStyle = BAND_FILL
    for (const band of options.bands) {
      const from = Math.max(x.getPixelForValue(band.from), left)
      const to = Math.min(x.getPixelForValue(band.to), right)
      if (to > from) {
        chart.ctx.fillRect(from, top, to - from, bottom - top)
      }
    }
    chart.ctx.restore()
  },
}

Chart.register(...registerables, zoomPlugin, bandsPlugin)

declare module 'chart.js' {
  interface PluginOptionsByType<TType extends ChartType> {
    spanBands?: { bands?: ChartSpan[] }
  }
}

/** Design-token-aligned series palette, brand teal first. */
export const DEFAULT_CHART_PALETTE: readonly string[] = [
  '#1d9e75',
  '#2563eb',
  '#f59e0b',
  '#ef4444',
  '#8b5cf6',
  '#14b8a6',
]

/** Configuration for the Chart.js provider. */
export interface ChartJsChartProviderConfig {
  /** Colour palette used for series without an explicit colour. */
  palette?: readonly string[]
}

/**
 * Picks a deterministic colour for a series, honouring an explicit colour when
 * provided and otherwise cycling the palette.
 *
 * @param index - Zero-based series index.
 * @param explicit - The series' own colour, if any.
 * @param palette - Palette to cycle when no explicit colour is set.
 * @returns A concrete colour string.
 */
function colorFor(index: number, explicit: string | undefined, palette: readonly string[]): string {
  if (explicit) {
    return explicit
  }
  // The literal fallback guards the (impossible in practice) empty-palette case
  // so the return type stays a non-nullable string under noUncheckedIndexedAccess.
  return palette[index % palette.length] ?? DEFAULT_CHART_PALETTE[0] ?? '#1d9e75'
}

/** Converts a 6-digit hex colour to an `rgba()` string at the given alpha. */
function hexToRgba(hex: string, alpha: number): string {
  const normalized = hex.replace('#', '')
  const r = Number.parseInt(normalized.slice(0, 2), 16)
  const g = Number.parseInt(normalized.slice(2, 4), 16)
  const b = Number.parseInt(normalized.slice(4, 6), 16)
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}

/**
 * Opacity of the flat fill under line/area charts. A calm translucent tint
 * rather than a gradient, per the design system's "flat fills with opacity"
 * rule.
 */
const AREA_FILL_ALPHA = 0.15

/** Radius of the marker drawn when a series has a single point (a line needs two to show). */
const SINGLE_POINT_RADIUS = 4

/**
 * Point marker radius for a series: hidden on lines with several points, but
 * visible when there is only one so it still renders.
 *
 * @param data - The series values.
 * @returns The Chart.js `pointRadius`.
 */
function pointRadiusFor(data: readonly number[]): number {
  return data.length === 1 ? SINGLE_POINT_RADIUS : 0
}

/**
 * Translates seam {@link ChartRenderOptions} into a Chart.js configuration.
 * Pure and deterministic so it can be unit-tested without a canvas.
 *
 * @param options - The chart to render.
 * @param palette - Optional colour palette for series without explicit colours.
 * @returns A Chart.js configuration object.
 */
export function buildChartConfiguration(
  options: ChartRenderOptions,
  palette: readonly string[] = DEFAULT_CHART_PALETTE,
): ChartConfiguration<'line' | 'bar'> {
  const type: 'line' | 'bar' = options.kind === 'bar' ? 'bar' : 'line'

  const datasets: ChartDataset<'line' | 'bar'>[] = options.series.map((series, index) => {
    const color = colorFor(index, series.color, palette)
    // A dashed series is a reference/target line: render it as a dashed line
    // overlay regardless of the chart's geometry, so it sits on top of bars as a
    // mixed bar/line chart — mirroring v1's dashed target lines.
    if (series.dashed) {
      return {
        type: 'line',
        label: series.label,
        data: series.data,
        borderColor: color,
        backgroundColor: color,
        borderWidth: 2,
        borderDash: [6, 6],
        fill: false,
        tension: 0,
        pointRadius: pointRadiusFor(series.data),
      }
    }
    // Line/area charts get a flat translucent fill below the line (a calm tint,
    // not a gradient — per the design system); bars stay solid.
    const filled = type === 'line'
    return {
      label: series.label,
      data: series.data,
      borderColor: color,
      backgroundColor: filled ? hexToRgba(color, AREA_FILL_ALPHA) : color,
      borderWidth: 2,
      // `true` fills from the smallest value, which a reversed axis draws at the top.
      fill: filled && options.invertY ? 'start' : filled,
      tension: 0.3,
      pointRadius: pointRadiusFor(series.data),
    }
  })

  const bounds = options.yBounds

  return {
    type,
    data: {
      labels: options.labels ?? [],
      datasets,
    },
    options: {
      locale: numberLocale(),
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      plugins: {
        legend: { display: options.series.length > 1 },
        tooltip: {
          callbacks: {
            // X value (tooltip title): append the axis unit (e.g. `0.7 km`) so a
            // hover is self-describing. Distance-less charts pass no unit.
            title: (items) => {
              const raw = items[0]?.label ?? ''
              return options.xUnit && raw ? `${raw} ${options.xUnit}` : raw
            },
            // Y value: `<series>: <formatted>` using the domain formatter.
            label: (ctx) => {
              const y = ctx.parsed.y
              if (y === null || y === undefined) {
                return ctx.dataset.label ?? ''
              }
              const formatted = options.valueFormat?.(y) ?? String(y)
              return ctx.dataset.label ? `${ctx.dataset.label}: ${formatted}` : formatted
            },
          },
        },
        // Zoom along the x-axis: wheel or a dragged zone with a mouse, pinch on
        // touch. Dragging selects, so panning with a mouse takes Shift; a
        // finger pans across without it; a vertical swipe scrolls the page (see `mount`).
        zoom: options.zoom
          ? {
              zoom: {
                wheel: { enabled: true },
                pinch: { enabled: true },
                drag: { enabled: true, backgroundColor: BAND_FILL },
                mode: 'x',
              },
              pan: { enabled: true, mode: 'x', modifierKey: 'shift' },
            }
          : undefined,
        spanBands: { bands: options.bands ?? [] },
      },
      scales: {
        x: {
          display: true,
          min: options.zoom ? options.window?.from : undefined,
          max: options.zoom ? options.window?.to : undefined,
        },
        y: {
          display: true,
          reverse: options.invertY ?? false,
          ...(bounds && { min: bounds.min, max: bounds.max }),
          ticks: {
            ...(options.valueFormat && {
              callback: (value: number | string) =>
                options.valueFormat?.(Number(value)) ?? String(value),
            }),
            // Chart.js would add a tick at an imposed bound, at whatever odd value it falls.
            ...(bounds && { includeBounds: false }),
          },
        },
      },
    },
  }
}

/**
 * Creates a Chart.js-backed chart provider.
 *
 * @param config - Optional palette override.
 * @returns A {@link ChartProvider} ready to register via `setChartProvider`.
 */
export function createChartJsChartProvider(config: ChartJsChartProviderConfig = {}): ChartProvider {
  const palette = config.palette ?? DEFAULT_CHART_PALETTE

  return {
    name: 'chartjs',
    mount(target: HTMLElement, options: ChartRenderOptions): ChartInstance {
      const canvas = document.createElement('canvas')
      if (options.zoom) {
        // An `!important` `pan-y` beats the inline `touch-action: none` hammerjs keeps rewriting, so the page
        // scrolls under a finger; literal, as a composed utility computed `auto` on WebView 113.
        canvas.classList.add('[touch-action:pan-y]!')
      }
      target.replaceChildren(canvas)

      let current = options
      // Set while the window is applied from outside, so that it is not reported back as a user gesture.
      let applying = false

      const report = (): void => {
        const x = chart.scales.x
        if (applying || !x) {
          return
        }
        const last = (chart.data.labels?.length ?? 0) - 1
        const whole = x.min <= 0 && x.max >= last
        current.onWindowChange?.(whole ? null : { from: x.min, to: x.max })
      }

      const configure = (next: ChartRenderOptions): ChartConfiguration<'line' | 'bar'> => {
        const config = buildChartConfiguration(next, palette)
        const zoom = config.options?.plugins?.zoom
        if (zoom?.zoom && zoom.pan) {
          zoom.zoom.onZoomComplete = report
          zoom.pan.onPanComplete = report
        }
        return config
      }

      const applyWindow = (next: ChartRenderOptions): void => {
        const x = chart.scales.x
        if (!next.zoom || !x) {
          return
        }
        const last = (chart.data.labels?.length ?? 0) - 1
        const from = next.window?.from ?? 0
        const to = next.window?.to ?? last
        if (x.min === from && x.max === to) {
          return
        }
        applying = true
        if (next.window) {
          chart.zoomScale('x', { min: from, max: to }, 'none')
        } else {
          chart.resetZoom('none')
        }
        applying = false
      }

      const initialConfig = configure(options)
      let currentType = initialConfig.type
      let chart = new Chart(canvas, initialConfig)

      // Window applied after construction: the zoom plugin resets to the limits of the first build.
      const rebuild = (): void => {
        chart.destroy()
        const config = configure({ ...current, window: null })
        chart = new Chart(canvas, config)
        currentType = config.type
        applyWindow(current)
      }

      if (options.zoom) {
        canvas.addEventListener('dblclick', () => current.onWindowChange?.(null))
        // The zoom plugin ignores `pancancel`: a pan the browser takes over leaves it deaf, until rebuilt.
        canvas.addEventListener('pointercancel', () => {
          if (chart.isZoomingOrPanning()) {
            rebuild()
          }
        })
      }

      return {
        update(next: ChartRenderOptions): void {
          current = next
          const nextConfig = configure(next)
          // Chart.js can't swap a chart's geometry in place, so recreate when
          // the kind changes; otherwise patch the data and re-render.
          if (currentType !== nextConfig.type) {
            rebuild()
            return
          }
          chart.data = nextConfig.data
          if (chart.options.plugins) {
            chart.options.plugins.spanBands = { bands: next.bands ?? [] }
          }
          chart.options.locale = nextConfig.options?.locale
          // Before `applyWindow`: `resetZoom` puts back the bounds of every scale,
          // reading those of `y` from its options at that moment.
          if (chart.options.scales && nextConfig.options?.scales?.y) {
            chart.options.scales.y = nextConfig.options.scales.y
          }
          chart.update()
          applyWindow(next)
        },
        destroy(): void {
          chart.destroy()
        },
      }
    },
  }
}
