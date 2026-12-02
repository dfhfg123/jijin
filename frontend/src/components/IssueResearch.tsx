import { useMemo } from 'react'
import { api } from '../lib/api'
import { useApi } from '../lib/useApi'
import Chart, { PALETTE, xAxis, yAxis } from './Chart'
import { Badge, CaliberNote, Card, Delta, Empty, ErrorBox, Loading, NumCell } from './ui'
import { fmt, fmtInt } from '../lib/format'

type Props = { statDate: string; category?: string; managerId?: string }

export default function IssueResearch({ statDate, category = '', managerId = '' }: Props) {
  const { data, error, loading } = useApi(
    () => api.issueAnalysis({ stat_date: statDate, months: 24, category, manager_id: managerId }),
    [statDate, category, managerId],
  )

  const monthlyOption = useMemo(() => {
    const rows = data?.monthly || []
    if (!rows.length) return null
    return {
      grid: { top: 34, left: 44, right: 46, bottom: 26 },
      legend: { top: 0 },
      tooltip: { trigger: 'axis' },
      xAxis: xAxis(rows.map((x: any) => x.month), {
        boundaryGap: true,
        axisLabel: { fontSize: 10, color: '#7A7468', formatter: (d: string) => d.slice(2) },
      }),
      yAxis: [
        yAxis({ name: '只', nameTextStyle: { color: '#9A9484', fontSize: 10 } }),
        yAxis({ name: '亿元', nameTextStyle: { color: '#9A9484', fontSize: 10 }, splitLine: { show: false } }),
      ],
      series: [
        {
          name: '进入募集期',
          type: 'bar',
          barWidth: 7,
          itemStyle: { color: '#A98A4B' },
          data: rows.map((x: any) => x.issue_count),
        },
        {
          name: '公告成立',
          type: 'bar',
          barWidth: 7,
          itemStyle: { color: '#0B5B47' },
          data: rows.map((x: any) => x.establish_count),
        },
        {
          name: '成立募集规模',
          type: 'line',
          yAxisIndex: 1,
          smooth: true,
          symbol: 'circle',
          symbolSize: 4,
          lineStyle: { width: 1.6, color: '#1E3A5F' },
          itemStyle: { color: '#1E3A5F' },
          data: rows.map((x: any) => x.raised_yi),
        },
      ],
    }
  }, [data])

  const categoryOption = useMemo(() => {
    const rows = (data?.category_summary || []).filter((x: any) => (x.raised_yi || 0) > 0)
    if (!rows.length) return null
    return {
      tooltip: {
        trigger: 'item',
        formatter: (p: any) => `${p.name}<br/>${fmt(p.value, 2)} 亿元<br/>占近 12 月 ${p.percent}%`,
      },
      series: [
        {
          type: 'pie',
          radius: ['42%', '72%'],
          center: ['50%', '48%'],
          itemStyle: { borderColor: '#fff', borderWidth: 2 },
          label: { show: false },
          data: rows.map((x: any, i: number) => ({
            name: x.category_name,
            value: x.raised_yi,
            itemStyle: { color: PALETTE[i % PALETTE.length] },
          })),
        },
      ],
    }
  }, [data])

  if (error) return <ErrorBox error={error} />
  if (loading && !data) return <Loading text="正在计算发行专题" />
  if (!data || !data.monthly?.length) {
    return (
      <Card eyebrow="B4 · 发行专题" title="近 12 个月发行市场在变冷还是变热？">
        <Empty text="当前数据尚未生成全市场新发表，发行专题暂不可用。" />
        {data?.note && <CaliberNote>{data.note}</CaliberNote>}
      </Card>
    )
  }

  const s = data.summary || {}
  const c = data.concentration || {}
  const catRows = data.category_summary || []
  const topProducts = data.top_products || []
  const topManagers = data.top_managers || []

  return (
    <div className="space-y-4">
      <Card
        eyebrow="B4 · 发行专题"
        title="近 12 个月发行市场在变冷还是变热？"
        note={`统计截止 ${data.stat_date}；成立口径按公告成立日归月，发行口径按募集起始日归月。`}
        right={<Badge tone="neutral">全市场公开列表</Badge>}
      >
        <div className="grid grid-cols-2 gap-px border border-line bg-line md:grid-cols-4">
          <Kpi
            label="近 12 月成立"
            value={fmtInt(s.establish_count)}
            unit="只"
            note={<Delta value={s.establish_count_yoy_pct} suffix=" 同比" />}
          />
          <Kpi
            label="成立募集规模"
            value={fmt(s.raised_yi, 2)}
            unit="亿元"
            note={<Delta value={s.raised_yi_yoy_pct} suffix=" 同比" />}
          />
          <Kpi label="平均单只募集" value={fmt(s.avg_raised_yi, 2)} unit="亿元" note={`发行事件 ${fmtInt(s.issue_count)} 起`} />
          <Kpi
            label="头部 5 家管理人集中度"
            value={fmt(c.top5_share_pct, 1)}
            unit="%"
            note={c.hhi != null ? `HHI ${fmt(c.hhi, 0)} · ${c.manager_count || 0} 家管理人` : '—'}
          />
        </div>
        <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-[10.5px] text-muted">
          <span>峰值月份 <span className="num text-ink-2">{s.peak_month || '—'}</span> · {fmtInt(s.peak_count)} 只</span>
          <span>头部 10 家集中度 <span className="num text-ink-2">{fmt(c.top10_share_pct, 1)}%</span></span>
          <span>发行/成立事件比 <span className="num text-ink-2">{s.establish_count ? fmt(s.issue_count / s.establish_count, 2) : '—'}</span></span>
        </div>
        <CaliberNote>{data.note}</CaliberNote>
      </Card>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2" eyebrow="节奏" title="月度发行、成立与募集规模（近 24 个月）" note="柱子为事件数，折线为成立募集规模；发行与成立是不同事件，不应直接相减。">
          {monthlyOption ? <Chart option={monthlyOption as any} height={300} /> : <Empty />}
        </Card>
        <Card eyebrow="结构" title="近 12 月分类募集规模" note="按成立产品的主产品去重口径汇总；分类为东财二级标签映射。">
          {categoryOption ? <Chart option={categoryOption as any} height={300} /> : <Empty />}
          <div className="mt-2 space-y-1">
            {catRows.slice(0, 6).map((x: any, i: number) => (
              <div key={x.category_code} className="flex items-center justify-between gap-2 border-b border-line/60 py-1 text-[11px] last:border-0">
                <span className="flex min-w-0 items-center gap-1.5">
                  <span className="h-1.5 w-1.5 shrink-0" style={{ background: PALETTE[i % PALETTE.length] }} />
                  <span className="truncate text-ink-2">{x.category_name}</span>
                </span>
                <span className="num shrink-0 text-muted">{fmt(x.raised_yi, 2)} 亿 · {fmt(x.share_pct, 1)}%</span>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-5">
        <Card className="xl:col-span-3" eyebrow="头部产品" title="近 12 月成立募集规模 TOP 10" note="按主产品去重，A/C 份额合并；展示该组披露的募集规模。">
          <div className="scroll-thin overflow-x-auto">
            <table className="w-full table-dense min-w-[680px]">
              <thead>
                <tr>
                  <th className="w-8">#</th>
                  <th>产品</th>
                  <th>分类</th>
                  <th>管理人</th>
                  <th>成立日</th>
                  <th className="text-right">募集规模(亿元)</th>
                </tr>
              </thead>
              <tbody>
                {topProducts.map((x: any, i: number) => (
                  <tr key={`${x.fund_code}-${i}`}>
                    <td className="num text-muted">{i + 1}</td>
                    <td className="max-w-[190px]">
                      <div className="truncate text-ink-2">{x.fund_name}</div>
                      <div className="num text-[10px] text-muted">{x.fund_code}</div>
                    </td>
                    <td className="text-[11px] text-muted">{x.category_name}</td>
                    <td className="max-w-[120px] truncate text-[11px] text-muted">{x.manager_name}</td>
                    <td className="num text-[11px] text-muted">{x.establish_date}</td>
                    <td className="text-right"><NumCell v={x.raised_amount_yi} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card className="xl:col-span-2" eyebrow="集中度" title="管理人募集规模 TOP 10" note={`按管理人汇总近 12 月成立产品募集规模；HHI 越高表示头部越集中。`}>
          <div className="scroll-thin overflow-x-auto">
            <table className="w-full table-dense min-w-[420px]">
              <thead>
                <tr>
                  <th>管理人</th>
                  <th className="text-right">成立</th>
                  <th className="text-right">募集(亿元)</th>
                  <th className="text-right">份额</th>
                </tr>
              </thead>
              <tbody>
                {topManagers.map((x: any) => (
                  <tr key={x.manager_name}>
                    <td className="max-w-[150px] truncate text-[11px] text-ink-2">{x.manager_name}</td>
                    <td className="text-right"><span className="num text-[11px]">{fmtInt(x.count)} 只</span></td>
                    <td className="text-right"><NumCell v={x.raised_yi} /></td>
                    <td className="text-right"><span className="num text-[11px] text-muted">{fmt(x.share_pct, 1)}%</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <CaliberNote>集中度按募集规模计算，若部分产品未披露募集规模，份额会低估或不可比。</CaliberNote>
        </Card>
      </div>
    </div>
  )
}

function Kpi({ label, value, unit, note }: { label: string; value: React.ReactNode; unit?: string; note?: React.ReactNode }) {
  return (
    <div className="bg-surface px-3.5 py-3">
      <div className="text-[10.5px] text-muted">{label}</div>
      <div className="mt-1 flex items-baseline gap-1">
        <span className="num text-[19px] leading-none text-ink">{value}</span>
        {unit && <span className="text-[9.5px] text-muted">{unit}</span>}
      </div>
      {note && <div className="mt-1 text-[9.5px] text-muted">{note}</div>}
    </div>
  )
}
