import { useMemo } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../lib/api'
import { useApi } from '../lib/useApi'
import { useDash } from '../lib/store'
import { getMgrSel, toggleMgr } from '../lib/compare'
import Chart, { PALETTE, xAxis, yAxis } from '../components/Chart'
import { Badge, CaliberNote, Card, Delta, Empty, ErrorBox, Loading, NumCell } from '../components/ui'
import { aum, dayLabel, fmt, fmtInt } from '../lib/format'
import { useState } from 'react'

export default function ManagerDetail() {
  const { managerId = '' } = useParams()
  const [sp] = useSearchParams()
  const { statDate } = useDash()
  const nav = useNavigate()
  const [sel, setSel] = useState(getMgrSel())
  const { data: raw, error, loading } = useApi(() => api.manager(managerId, { stat_date: sp.get('stat_date') || statDate }), [managerId, sp.get('stat_date'), statDate])
  const data: any = raw

  const aumOption = useMemo(() => {
    const h = data?.history || []
    if (!h.length) return null
    return {
      grid: { top: 26, left: 48, right: 44, bottom: 24 },
      tooltip: { trigger: 'axis' },
      legend: { top: 0 },
      xAxis: xAxis(h.map((p: any) => p.stat_date), { axisLabel: { fontSize: 10, color: '#7A7468', formatter: (d: string) => d.slice(2, 7) } }),
      yAxis: [yAxis({ name: '亿元', nameTextStyle: { color: '#9A9484', fontSize: 10 } }), yAxis({ name: '名次', inverse: true, nameTextStyle: { color: '#9A9484', fontSize: 10 }, splitLine: { show: false } })],
      series: [
        { name: '非货币规模', type: 'line', smooth: true, symbol: 'none', lineStyle: { width: 2, color: '#0B5B47' }, areaStyle: { color: 'rgba(11,91,71,0.08)' }, data: h.map((p: any) => p.non_money_aum_yi) },
        { name: '总规模', type: 'line', smooth: true, symbol: 'none', lineStyle: { width: 1.2, color: '#A98A4B', type: 'dashed' }, data: h.map((p: any) => p.aum_yi) },
        { name: '规模排名', type: 'line', yAxisIndex: 1, smooth: true, symbol: 'circle', symbolSize: 3, lineStyle: { width: 1.2, color: '#1E3A5F' }, data: h.map((p: any) => p.rank) },
      ],
    }
  }, [data])

  const mixOption = useMemo(() => {
    const items = data?.category_mix || []
    if (!items.length) return null
    return {
      tooltip: { trigger: 'item', formatter: (p: any) => `${p.name}<br/>${fmt(p.value, 2)} 亿元<br/>占比 ${p.percent}%` },
      series: [
        {
          type: 'pie',
          radius: ['46%', '74%'],
          center: ['50%', '50%'],
          itemStyle: { borderColor: '#fff', borderWidth: 2 },
          label: { show: false },
          data: items.map((i: any, idx: number) => ({ name: i.category_name, value: i.aum_yi, itemStyle: { color: PALETTE[idx % PALETTE.length] } })),
        },
      ],
    }
  }, [data])

  if (error) return <ErrorBox error={error} />
  if (loading && !data) return <Loading text="正在读取管理人数据" />

  const m = data.manager
  const r = data.rank || {}
  const inSel = sel.includes(m.manager_id)

  return (
    <div className="space-y-4">
      <div className="card px-5 py-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 text-[10.5px] text-muted">
              <button className="hover:text-accent" onClick={() => nav(-1)}>← 返回</button>
              <span className="text-line-strong">/</span>
              <span>管理人</span>
            </div>
            <h2 className="mt-2 font-serif text-[24px] text-ink">{m.manager_name}</h2>
            <div className="mt-1 flex flex-wrap items-center gap-x-4 text-[11px] text-muted">
              <span>简称 <span className="text-ink-2">{m.short_name}</span></span>
              <span>成立 <span className="num">{m.established_date}</span></span>
              <span>统计截止 <span className="num">{dayLabel(data.stat_date)}</span></span>
              {r.rank && <Badge tone="accent">非货币规模第 {r.rank} 名</Badge>}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button className={`btn text-[11px] ${inSel ? 'btn-primary' : ''}`} onClick={() => { toggleMgr(m.manager_id); setSel(getMgrSel()) }}>
              {inSel ? '✓ 已在对比' : '+ 加入对比'}
            </button>
            <Link className="btn text-[11px]" to={`/peers?tab=managers&mids=${Array.from(new Set([m.manager_id, ...sel])).slice(0, 5).join(',')}`}>管理人对比</Link>
            <Link className="btn text-[11px]" to={`/funds?manager=${m.manager_id}&stat_date=${statDate}`}>产品池</Link>
          </div>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-px border border-line bg-line md:grid-cols-3 xl:grid-cols-6">
          <Kpi label="非货币规模" value={aum(r.non_money_aum_yi).text} unit={aum(0).unit} note={`总规模 ${aum(r.aum_yi).full}`} />
          <Kpi label="样本份额" value={fmt(r.market_share_pct, 2)} unit="%" note="占样本总规模" />
          <Kpi label="样本产品数" value={fmtInt(r.fund_count)} unit="只" note={`份额 ${fmtInt(r.share_count)} 个`} />
          <Kpi label="排名变化" value={r.rank_change > 0 ? `↑ ${r.rank_change}` : r.rank_change < 0 ? `↓ ${Math.abs(r.rank_change)}` : '持平'} note={`上期第 ${r.prev_rank ?? '—'} 名`} />
          <Kpi label="近12月新发" value={fmtInt(data.new_funds_12m)} unit="只" note="公告成立口径" />
          <Kpi label="平均近1年收益" value={<Delta value={data.avg_ret_1y} />} note={`平均综合费率 ${fmt(data.avg_total_fee_pct, 2)}%`} />
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-5">
        <Card className="xl:col-span-3" eyebrow="规模轨迹" title="规模与排名历史" note="排名按非货币规模；右轴名次向下为更优。">
          {aumOption ? <Chart option={aumOption as any} height={300} /> : <Empty />}
          <CaliberNote>{data.note}</CaliberNote>
        </Card>

        <Card className="xl:col-span-2" eyebrow="业务结构" title="分类规模构成" note="点击图例外的分类可进入该管理人在该分类下的产品池。">
          {mixOption ? <Chart option={mixOption as any} height={240} /> : <Empty />}
          <div className="mt-2 space-y-1">
            {(data.category_mix || []).map((c: any, idx: number) => (
              <Link
                key={c.category_code}
                to={`/funds?category=${c.category_code}&manager=${m.manager_id}&stat_date=${statDate}`}
                className="flex items-center justify-between gap-2 border-b border-line/60 py-1 text-[11px] last:border-0 hover:text-accent"
              >
                <span className="flex items-center gap-1.5">
                  <span className="h-1.5 w-1.5" style={{ background: PALETTE[idx % PALETTE.length] }} />
                  {c.category_name}
                </span>
                <span className="num text-muted">{fmt(c.aum_yi, 2)} 亿元 · {c.fund_count} 只</span>
              </Link>
            ))}
          </div>
        </Card>
      </div>

      <Card
        eyebrow="旗下产品"
        title={`规模前 ${Math.min(50, data.funds?.length || 0)} 只产品`}
        note="按规模降序；点击进入产品详情，可继续做同类对比。"
        right={<Link className="text-[11px] text-accent hover:underline" to={`/funds?manager=${m.manager_id}&stat_date=${statDate}`}>全部 {data.fund_count} 只 →</Link>}
      >
        <div className="scroll-thin max-h-[420px] overflow-y-auto">
          <table className="w-full table-dense">
            <thead>
              <tr>
                <th>产品</th>
                <th>分类</th>
                <th className="text-right">规模(亿元)</th>
                <th className="text-right">近1月</th>
                <th className="text-right">年初至今</th>
                <th className="text-right">近1年</th>
                <th className="text-right">最大回撤</th>
                <th className="text-right">同类排名</th>
                <th className="text-right">综合费率</th>
              </tr>
            </thead>
            <tbody>
              {(data.funds || []).map((f: any) => (
                <tr key={f.fund_id} className="cursor-pointer" onClick={() => nav(`/funds/${f.fund_id}?stat_date=${statDate}`)}>
                  <td className="max-w-[200px]">
                    <div className="truncate text-ink-2">{f.fund_name}</div>
                    <div className="num text-[10px] text-muted">{f.fund_code}</div>
                  </td>
                  <td className="text-[11px] text-muted">{f.category_name}</td>
                  <td className="text-right"><NumCell v={f.aum_yi} /></td>
                  <td className="text-right"><Delta value={f.ret_1m} /></td>
                  <td className="text-right"><Delta value={f.ret_ytd} /></td>
                  <td className="text-right"><Delta value={f.ret_1y} /></td>
                  <td className="text-right"><NumCell v={f.max_drawdown_1y} unit="%" /></td>
                  <td className="text-right"><span className="num text-[11px]">{f.peer_rank || '—'}<span className="text-muted">/{f.peer_count || '—'}</span></span></td>
                  <td className="text-right"><NumCell v={f.total_fee_pct} unit="%" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}

function Kpi({ label, value, unit, note }: { label: string; value: React.ReactNode; unit?: string; note?: string }) {
  return (
    <div className="bg-surface px-3.5 py-3">
      <div className="text-[10.5px] text-muted">{label}</div>
      <div className="mt-1 flex items-baseline gap-1">
        <span className="num text-[19px] leading-none text-ink">{value}</span>
        {unit && <span className="text-[9.5px] text-muted">{unit}</span>}
      </div>
      {note && <div className="mt-1 truncate text-[9.5px] text-muted">{note}</div>}
    </div>
  )
}
