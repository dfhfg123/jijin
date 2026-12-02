import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../lib/api'
import { useApi } from '../lib/useApi'
import { useDash } from '../lib/store'
import Chart, { PALETTE, xAxis, yAxis } from '../components/Chart'
import IssueResearch from '../components/IssueResearch'
import { Badge, CaliberNote, Card, Empty, ErrorBox, Loading, NumCell, PageHeader, Segmented, Tabs } from '../components/ui'
import { dayLabel, fmt, fmtInt } from '../lib/format'

export default function Issues() {
  const { statDate, category, manager } = useDash()
  const nav = useNavigate()
  const [sp] = useSearchParams()
  const [days, setDays] = useState(90)
  const [tab, setTab] = useState('issued')
  const [scope, setScope] = useState(sp.get('scope') === 'sample' ? 'sample' : 'market')

  useEffect(() => {
    const u = new URL(location.href)
    if (scope === 'market') u.searchParams.delete('scope')
    else u.searchParams.set('scope', scope)
    history.replaceState(null, '', u)
  }, [scope])

  const { data, error, loading } = useApi(
    () => api.issues({ stat_date: statDate, days, category, manager_id: manager, scope }),
    [statDate, days, category, manager, scope],
  )

  const trendOption = useMemo(() => {
    const ti = data?.trend_issue || []
    const te = data?.trend_establish || []
    if (!ti.length && !te.length) return null
    const months = Array.from(new Set([...ti.map((x: any) => x.month), ...te.map((x: any) => x.month)])).sort()
    return {
      grid: { top: 34, left: 42, right: 52, bottom: 26 },
      legend: { top: 0 },
      tooltip: { trigger: 'axis' },
      xAxis: xAxis(months as string[], { boundaryGap: true, axisLabel: { fontSize: 10, color: '#7A7468', formatter: (d: string) => d.slice(2, 7) } }),
      yAxis: [
        yAxis({ name: '只', nameTextStyle: { color: '#9A9484', fontSize: 10 } }),
        yAxis({ name: '亿元', nameTextStyle: { color: '#9A9484', fontSize: 10 }, splitLine: { show: false } }),
      ],
      series: [
        {
          name: '进入募集期',
          type: 'bar',
          barWidth: 9,
          itemStyle: { color: '#A98A4B' },
          data: months.map((m: string) => ti.find((x: any) => x.month === m)?.issue_count ?? 0),
        },
        {
          name: '公告成立',
          type: 'bar',
          barWidth: 9,
          itemStyle: { color: '#0B5B47' },
          data: months.map((m: string) => te.find((x: any) => x.month === m)?.establish_count ?? 0),
        },
        {
          name: '成立募集规模',
          type: 'line',
          yAxisIndex: 1,
          smooth: true,
          symbol: 'circle',
          symbolSize: 4,
          lineStyle: { width: 1.5, color: '#1E3A5F' },
          itemStyle: { color: '#1E3A5F' },
          data: months.map((m: string) => te.find((x: any) => x.month === m)?.raised_yi ?? null),
        },
      ],
    }
  }, [data])

  const catOption = useMemo(() => {
    const items = (data?.category_mix || []).slice().reverse()
    if (!items.length) return null
    return {
      grid: { left: 8, right: 36, top: 4, bottom: 4, containLabel: true },
      tooltip: { trigger: 'item' },
      xAxis: { type: 'value', show: false },
      yAxis: { type: 'category', data: items.map((i: any) => i.category_name), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { fontSize: 10, color: '#3C4045' } },
      series: [
        {
          type: 'bar',
          barWidth: 10,
          data: items.map((i: any) => ({ value: i.count, itemStyle: { color: PALETTE[items.length - 1 - items.indexOf(i)] || '#0B5B47' } })),
          label: { show: true, position: 'right', fontSize: 10, color: '#7A7468', formatter: '{c}' },
        },
      ],
    }
  }, [data])

  const mgrOption = useMemo(() => {
    const items = (data?.manager_ranking || []).slice().reverse()
    if (!items.length) return null
    return {
      grid: { left: 8, right: 46, top: 4, bottom: 4, containLabel: true },
      tooltip: { trigger: 'item', formatter: (p: any) => `${items[p.dataIndex].manager_name}<br/>新成立 ${items[p.dataIndex].count} 只<br/>募集规模 ${fmt(items[p.dataIndex].raised_yi, 2)} 亿元` },
      xAxis: { type: 'value', show: false },
      yAxis: { type: 'category', data: items.map((i: any) => i.manager_name), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { fontSize: 10, color: '#3C4045' } },
      series: [{ type: 'bar', barWidth: 9, data: items.map((i: any) => i.count), itemStyle: { color: '#B5502F' } }],
    }
  }, [data])

  if (error) return <ErrorBox error={error} />
  if (loading && !data) return <Loading text="正在读取发行数据" />

  const established = data?.established || []
  const raisedTotal = established.reduce((s: number, i: any) => s + (i.raised_amount_yi || 0), 0)
  const issued = data?.issued || []

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="Scenario B · 产品动态"
        hint={{
          title: '新发与成立：产品供给的节奏与结构',
          body: '区分「进入募集期（发行）」与「公告成立」两个不同事件，避免把发行数量误当作成立数量。发行反映供给意愿，成立与募集规模反映真实募集结果。',
          points: [
            '发行与成立按事件发生日归属，同一产品可能跨月',
            '窗口内成立数量与募集规模按公告成立日统计',
            scope === 'market'
              ? '全市场公开列表：东方财富天天基金，按主产品去重，A/C 份额合并计数；不是 AMAC 官方统计'
              : '产品样本口径：仅覆盖 1,200 只跟踪样本内的新发事件，不代表全市场新发数量',
            scope === 'market' ? '公开列表中的产品不一定进入产品明细样本，因此不提供详情下钻' : '在售与成立分别下钻到产品详情',
          ],
        }}
        meta={[{ label: '统计截止', value: dayLabel(statDate) }]}
        right={
          <div className="flex flex-wrap items-center gap-3">
            <Tabs
              items={[
                { key: 'market', label: '全市场公开列表' },
                { key: 'sample', label: '产品样本口径' },
              ]}
              value={scope}
              onChange={setScope}
            />
            <Segmented
              items={[
                { key: '30', label: '近 30 天' },
                { key: '90', label: '近 90 天' },
                { key: '180', label: '近 180 天' },
              ]}
              value={String(days)}
              onChange={(k) => setDays(Number(k))}
            />
          </div>
        }
      />

      <div className="card px-5 py-4">
        <div className="grid grid-cols-2 gap-px border border-line bg-line md:grid-cols-4">
          <Kpi label="募集期内产品" value={fmtInt(issued.length)} unit="只" note={scope === 'market' ? '全市场公开列表，尚未公告成立' : '样本内进入募集期、尚未公告成立'} />
          <Kpi label="窗口内成立" value={fmtInt(established.length)} unit="只" note={`近 ${days} 天 · 主产品去重`} />
          <Kpi label="成立募集规模" value={fmt(raisedTotal, 2)} unit="亿元" note="窗口内合计，按主产品去重" />
          <Kpi label="平均单只募集" value={established.length ? fmt(raisedTotal / established.length, 2) : '—'} unit="亿元" note="简单平均" />
        </div>
        <CaliberNote>{data?.note}</CaliberNote>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2" eyebrow="B1 · 发行节奏" title="月度发行与成立数量、募集规模" note="柱=数量（左轴，只），线=成立募集规模（右轴，亿元）。">
          {trendOption ? <Chart option={trendOption as any} height={278} /> : <Empty />}
          <CaliberNote>月度统计按事件发生日归属月份；同一产品可能本月发行、次月成立，因此两条柱不等。</CaliberNote>
        </Card>

        <Card eyebrow="B1 · 类型结构" title="新成立产品的分类分布" note={scope === 'market' ? '全市场公开列表，按公告成立日归属窗口，主产品去重。' : '按公告成立日归属窗口。'}>
          {catOption ? <Chart option={catOption as any} height={278} /> : <Empty />}
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-5">
        <Card className="xl:col-span-2" eyebrow="B2 · 管理人供给" title="新成立产品数量 TOP 管理人" note={scope === 'market' ? '全市场公开列表，按发行公司统计；仅看数量，不评价产品优劣。' : '只看数量，不评价产品优劣。'}>
          {mgrOption ? <Chart option={mgrOption as any} height={300} onClick={(p: any) => {
            const it = (data?.manager_ranking || []).slice().reverse()[p.dataIndex]
            if (it?.manager_id) nav(`/managers/${it.manager_id}?stat_date=${statDate}`)
          }} /> : <Empty />}
        </Card>

        <Card
          className="xl:col-span-3"
          eyebrow="B3 · 明细"
          title={tab === 'issued' ? '募集期内产品' : '已成立产品'}
          note={`统计截止 ${dayLabel(data?.stat_date)}`}
          right={
            <Tabs
              items={[
                { key: 'issued', label: '募集期', count: issued.length },
                { key: 'established', label: '已成立', count: established.length },
              ]}
              value={tab}
              onChange={setTab}
            />
          }
        >
          <div className="scroll-thin max-h-[300px] overflow-y-auto">
            <table className="w-full table-dense">
              <thead>
                <tr>
                  <th>基金名称</th>
                  <th>分类</th>
                  <th>管理人</th>
                  <th className="text-right">募集起始</th>
                  <th className="text-right">募集结束</th>
                  <th className="text-right">{tab === 'issued' ? '状态' : '成立日'}</th>
                  <th className="text-right">募集规模(亿元)</th>
                </tr>
              </thead>
              <tbody>
                {(tab === 'issued' ? issued : established).map((f: any) => (
                  <tr key={f.issue_id} className={f.fund_id ? 'cursor-pointer' : ''} onClick={() => f.fund_id && nav(`/funds/${f.fund_id}?stat_date=${statDate}`)}>
                    <td className="max-w-[190px] truncate text-ink-2">{f.fund_name}</td>
                    <td className="text-[11px] text-muted">{f.category_name}</td>
                    <td className="max-w-[96px] truncate text-[11px] text-muted">{f.manager_name}</td>
                    <td className="num text-right text-[11px]">{dayLabel(f.issue_start)}</td>
                    <td className="num text-right text-[11px]">{dayLabel(f.issue_end)}</td>
                    <td className="text-right text-[11px]">
                      {tab === 'issued' ? <Badge tone="gold">{f.status}</Badge> : <span className="num">{dayLabel(f.establish_date)}</span>}
                    </td>
                    <td className="text-right"><NumCell v={f.raised_amount_yi} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <CaliberNote>募集规模为成立公告口径；未公布或尚未成立的产品显示为空，不以 0 代替。{scope === 'market' ? ' 全市场公开列表按主产品去重，A/C 份额合并计数；与产品样本口径不可混加。' : ''}</CaliberNote>
        </Card>
      </div>

      {scope === 'market' && <IssueResearch statDate={statDate} category={category} managerId={manager} />}
    </div>
  )
}

function Kpi({ label, value, unit, note }: { label: string; value: React.ReactNode; unit?: string; note?: string }) {
  return (
    <div className="bg-surface px-3.5 py-3">
      <div className="text-[10.5px] text-muted">{label}</div>
      <div className="mt-1 flex items-baseline gap-1">
        <span className="num text-[21px] leading-none text-ink">{value}</span>
        <span className="text-[10px] text-muted">{unit}</span>
      </div>
      {note && <div className="mt-1 text-[9.5px] text-muted">{note}</div>}
    </div>
  )
}
