import { useEffect, useMemo, useRef } from 'react'
import * as echarts from 'echarts'
import { CATEGORY_COLORS } from '../lib/format'

export const PALETTE = CATEGORY_COLORS

const axisCommon = {
  axisLine: { lineStyle: { color: '#C3BCA9' } },
  axisTick: { show: false },
  axisLabel: { color: '#7A7468', fontSize: 11, fontFamily: 'SF Mono, Menlo, monospace' },
  splitLine: { lineStyle: { color: '#EDE8DC', type: [3, 3] as number[] } },
}

export function baseOption(): echarts.EChartsOption {
  return {
    color: PALETTE,
    textStyle: { fontFamily: 'PingFang SC, Hiragino Sans GB, sans-serif', color: '#3C4045', fontSize: 12 },
    grid: { left: 52, right: 20, top: 24, bottom: 30, containLabel: true },
    tooltip: {
      backgroundColor: 'rgba(20,23,26,0.94)',
      borderWidth: 0,
      padding: [8, 10],
      textStyle: { color: '#F4F1EA', fontSize: 12 },
      extraCssText: 'box-shadow:0 8px 24px rgba(20,23,26,0.18);border-radius:2px;',
    },
    legend: {
      icon: 'rect',
      itemWidth: 8,
      itemHeight: 8,
      itemGap: 14,
      textStyle: { color: '#7A7468', fontSize: 11 },
      top: 0,
    },
  }
}

export const xAxis = (data: string[], opts: Record<string, any> = {}) => ({
  type: 'category' as const,
  data,
  boundaryGap: opts.boundaryGap ?? false,
  ...axisCommon,
  ...opts,
})

export const yAxis = (opts: Record<string, any> = {}) => ({
  type: 'value' as const,
  ...axisCommon,
  ...opts,
})

export const dashedSplit = { lineStyle: { color: '#EDE8DC', type: [3, 3] as number[] } }

type Props = {
  option: echarts.EChartsOption
  height?: number | string
  className?: string
  onClick?: (p: echarts.ECElementEvent) => void
}

export default function Chart({ option, height = 260, className = '', onClick }: Props) {
  const ref = useRef<HTMLDivElement>(null)
  const inst = useRef<echarts.ECharts | null>(null)

  useEffect(() => {
    if (!ref.current) return
    inst.current = echarts.init(ref.current, undefined, { renderer: 'canvas' })
    const ro = new ResizeObserver(() => inst.current?.resize())
    ro.observe(ref.current)
    return () => {
      ro.disconnect()
      inst.current?.dispose()
      inst.current = null
    }
  }, [])

  const merged = useMemo(() => {
    const base = baseOption()
    return { ...base, ...option, grid: { ...(base.grid as any), ...(option.grid as any) } }
  }, [option])

  useEffect(() => {
    inst.current?.setOption(merged as any, true)
  }, [merged])

  useEffect(() => {
    const h = inst.current
    if (!h || !onClick) return
    h.off('click')
    h.on('click', onClick as any)
    return () => {
      h.off('click')
    }
  }, [onClick])

  return <div ref={ref} className={className} style={{ height, width: '100%' }} />
}
