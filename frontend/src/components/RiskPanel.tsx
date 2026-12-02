import { useMemo } from 'react'
import Chart, { xAxis, yAxis } from '../components/Chart'
import { Card, CaliberNote, Empty } from '../components/ui'
import { fmt } from '../lib/format'

type NavPoint = { nav_date: string; nav_accum: number }

const TRADING_WEEKS = 52
const MIN_POINTS = 20

function pct(v: number | null | undefined) {
  return v === null || v === undefined || Number.isNaN(v) ? '—' : `${fmt(v, 2)}%`
}

export default function RiskPanel({ nav, statDate }: { nav: NavPoint[]; statDate?: string }) {
  const calc = useMemo(() => {
    const raw = (nav || []).filter((p) => Number.isFinite(p.nav_accum) && p.nav_accum > 0)
    // 产品净值可能是日频；风险指标统一按周频重采样（每周最后一个有效点），避免 53 个日频点被误当成一年。
    const byWeek = new Map<string, NavPoint>()
    for (const p of raw) {
      const d = new Date(`${p.nav_date}T00:00:00Z`)
      if (Number.isNaN(d.getTime())) continue
      const monday = new Date(d)
      monday.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7))
      byWeek.set(monday.toISOString().slice(0, 10), p)
    }
    const pts = [...byWeek.values()].sort((a, b) => a.nav_date.localeCompare(b.nav_date))
    if (pts.length < MIN_POINTS) return null

    // 最近一年（周频约 53 个点）；不足一年时退化为全部可用区间，并在口径中说明
    const win = pts.slice(-(TRADING_WEEKS + 1))
    const values = win.map((p) => p.nav_accum)
    const base = values[0]
    const last = values[values.length - 1]
    const ret1y = (last / base - 1) * 100
    const weekly = values.slice(1).map((v, i) => v / values[i] - 1)
    const mean = weekly.reduce((s, v) => s + v, 0) / weekly.length
    const variance = weekly.reduce((s, v) => s + (v - mean) ** 2, 0) / Math.max(1, weekly.length - 1)
    const annVol = Math.sqrt(variance) * Math.sqrt(TRADING_WEEKS) * 100
    const sharpe = annVol > 0 ? (mean * TRADING_WEEKS * 100) / annVol : null

    let peak = values[0]
    let maxDd = 0
    for (const v of values) {
      peak = Math.max(peak, v)
      maxDd = Math.min(maxDd, v / peak - 1)
    }
    const maxDdPct = maxDd * 100
    const calmar = maxDdPct < 0 ? ret1y / Math.abs(maxDdPct) : null

    let allPeak = pts[0].nav_accum
    const ddSeries = pts.map((p) => {
      allPeak = Math.max(allPeak, p.nav_accum)
      return { nav_date: p.nav_date, dd: (p.nav_accum / allPeak - 1) * 100 }
    })
    const currentDd = ddSeries[ddSeries.length - 1]?.dd ?? null

    // 滚动一年收益：每个周频点相对 52 周前
    const rolling: { nav_date: string; ret: number }[] = []
    for (let i = TRADING_WEEKS; i < pts.length; i++) {
      const prev = pts[i - TRADING_WEEKS].nav_accum
      if (prev > 0) rolling.push({ nav_date: pts[i].nav_date, ret: (pts[i].nav_accum / prev - 1) * 100 })
    }

    return {
      ret1y, annVol, sharpe, maxDdPct, calmar, currentDd,
      ddSeries: ddSeries.slice(-(TRADING_WEEKS * 2 + 1)),
      rollingLatest: rolling.length ? rolling[rolling.length - 1].ret : null,
      windowLabel: win.length >= TRADING_WEEKS ? '近 1 年（周频重采样）' : `可用区间 ${win[0].nav_date} → ${win[win.length - 1].nav_date}`,
      n: values.length,
    }
  }, [nav])

  const option = useMemo(() => {
    if (!calc) return null
    return {
      grid: { top: 16, left: 48, right: 18, bottom: 24 },
      tooltip: { trigger: 'axis', valueFormatter: (v: number) => `${fmt(v, 2)}%` },
      xAxis: xAxis(calc.ddSeries.map((p) => p.nav_date), {
        axisLabel: { fontSize: 10, color: '#7A7468', formatter: (d: string) => d.slice(2, 7) },
      }),
      yAxis: yAxis({
        name: '回撤 %', nameTextStyle: { color: '#9A9484', fontSize: 10 }, max: 0,
        axisLabel: { fontSize: 10, color: '#7A7468', formatter: (v: number) => `${fmt(v, 0)}%` },
      }),
      series: [
        {
          name: '水下回撤',
          type: 'line',
          symbol: 'none',
          lineStyle: { width: 1.6, color: '#B5502F' },
          areaStyle: { color: 'rgba(181,80,47,0.12)' },
          data: calc.ddSeries.map((p) => p.dd),
          markLine: { silent: true, symbol: 'none', lineStyle: { color: '#C3BCA9', type: 'dashed' }, label: { show: false }, data: [{ yAxis: 0 }] },
        },
      ],
    }
  }, [calc])

  if (!calc) {
    return (
      <Card eyebrow="风险刻画" title="回撤、波动与风险调整后收益" note="基于产品代表份额的复权累计净值计算。">
        <Empty text={`净值点不足（${(nav || []).length} 个），暂不计算风险指标`} />
        <CaliberNote>风险指标至少需要 {MIN_POINTS} 个净值点；不足时不作近似估算，避免给出误导性数字。</CaliberNote>
      </Card>
    )
  }

  return (
    <Card eyebrow="风险刻画" title="回撤、波动与风险调整后收益" note={calc.windowLabel}>
      <div className="grid grid-cols-2 gap-px border border-line bg-line md:grid-cols-3 xl:grid-cols-6">
        <Metric label="当前回撤" value={pct(calc.currentDd)} tone={calc.currentDd !== null && calc.currentDd < 0 ? 'brick' : 'ink'} note="相对历史高点" />
        <Metric label="近1年最大回撤" value={pct(calc.maxDdPct)} tone="brick" note="峰值到谷底" />
        <Metric label="年化波动" value={pct(calc.annVol)} note="周频 × √52" />
        <Metric label="Sharpe" value={calc.sharpe === null ? '—' : fmt(calc.sharpe, 2)} note="rf=0，年化" />
        <Metric label="Calmar" value={calc.calmar === null ? '—' : fmt(calc.calmar, 2)} note="区间收益 / |最大回撤|" />
        <Metric label="滚动1年收益" value={pct(calc.rollingLatest)} tone={calc.rollingLatest !== null && calc.rollingLatest < 0 ? 'brick' : 'accent'} note="最新周频点" />
      </div>
      {option ? <Chart option={option as any} height={230} /> : <Empty />}
      <CaliberNote>
        风险指标基于复权累计净值序列计算，区间为 {calc.windowLabel}；波动按周收益率年化（×√52），Sharpe 无风险利率取 0，Calmar=区间收益/|最大回撤|。
        水下回撤图展示相对历史高点的回撤幅度，越深表示离前高越远。指标用于同口径横向比较，不构成收益预测。
        {statDate ? ` 统计截止 ${statDate}。` : ''}
      </CaliberNote>
    </Card>
  )
}

function Metric({ label, value, note, tone }: { label: string; value: React.ReactNode; note?: string; tone?: 'ink' | 'accent' | 'brick' }) {
  const cls = tone === 'brick' ? 'text-brick' : tone === 'accent' ? 'text-accent' : 'text-ink'
  return (
    <div className="bg-surface px-3 py-2.5">
      <div className="text-[10px] text-muted">{label}</div>
      <div className={`num mt-1 text-[17px] leading-none ${cls}`}>{value}</div>
      {note && <div className="mt-1 text-[9px] text-muted">{note}</div>}
    </div>
  )
}
