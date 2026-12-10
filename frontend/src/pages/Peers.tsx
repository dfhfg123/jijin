import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../lib/api'
import { useApi } from '../lib/useApi'
import { useDash } from '../lib/store'
import { clearSel, getMgrSel, toggleMgr } from '../lib/compare'
import Chart, { PALETTE, xAxis, yAxis } from '../components/Chart'
import PeerScatter from '../components/PeerScatter'
import { AIInsight } from '../components/AIInsight'
import { Badge, CaliberNote, Card, Delta, Empty, ErrorBox, Loading, NumCell, PageHeader, Tabs } from '../components/ui'
import { dayLabel, fmt } from '../lib/format'

export default function Peers() {
  const [sp, setSp] = useSearchParams()
  const nav = useNavigate()
  const { statDate, meta } = useDash()
  const [tab, setTab] = useState(sp.get('tab') || 'funds')
  const [ids, setIds] = useState<string[]>((sp.get('ids') || '').split(',').filter(Boolean))
  const [mids, setMids] = useState<string[]>(
    sp.get('mids') ? (sp.get('mids') || '').split(',').filter(Boolean) : getMgrSel(),
  )
  const [kw, setKw] = useState('')
  const [results, setResults] = useState<any[]>([])
  const [sort, setSort] = useState<{ key: string; dir: 'asc' | 'desc' }>({ key: 'range_ret', dir: 'desc' })

  useEffect(() => {
    const h = () => setMids(getMgrSel())
    window.addEventListener('compare-change', h)
    return () => window.removeEventListener('compare-change', h)
  }, [])

  useEffect(() => {
    const u = new URL(location.href)
    if (ids.length) u.searchParams.set('ids', ids.join(','))
    else u.searchParams.delete('ids')
    if (mids.length) u.searchParams.set('mids', mids.join(','))
    else u.searchParams.delete('mids')
    u.searchParams.set('tab', tab)
    history.replaceState(null, '', u)
  }, [ids, mids, tab])

  useEffect(() => {
    if (!kw.trim()) {
      setResults([])
      return
    }
    const t = setTimeout(() => {
      api.searchFunds({ keyword: kw, limit: 8 }).then((d) => setResults(d.items)).catch(() => setResults([]))
    }, 220)
    return () => clearTimeout(t)
  }, [kw])

  const cmp = useApi(
    () => (tab === 'funds' ? (ids.length ? api.compareFunds({ ids: ids.join(','), stat_date: statDate }) : Promise.resolve(null)) : Promise.resolve(null)),
    [tab, ids.join(','), statDate],
  )
  const mcmp = useApi(
    () => (tab === 'managers' && mids.length ? api.compareManagers({ ids: mids.join(','), stat_date: statDate }) : Promise.resolve(null)),
    [tab, mids.join(','), statDate],
  )

  const sortedItems = useMemo(() => {
    const items = [...(cmp.data?.items || [])]
    return items.sort((a: any, b: any) => {
      const av = Number(a[sort.key])
      const bv = Number(b[sort.key])
      if (!Number.isFinite(av) && !Number.isFinite(bv)) return 0
      if (!Number.isFinite(av)) return 1
      if (!Number.isFinite(bv)) return -1
      return sort.dir === 'desc' ? bv - av : av - bv
    })
  }, [cmp.data, sort])

  const navOption = useMemo(() => {
    const series = cmp.data?.series || []
    if (series.length < 1) return null
    return {
      grid: { top: 34, left: 48, right: 16, bottom: 24 },
      legend: { top: 0 },
      tooltip: { trigger: 'axis', valueFormatter: (v: number) => fmt(v, 2) },
      xAxis: xAxis(series[0].points.map((p: any) => p.nav_date), { axisLabel: { fontSize: 10, color: '#7A7468', formatter: (d: string) => d.slice(2, 7) } }),
      yAxis: yAxis({ scale: true, name: '基准化指数(期初=100)', nameTextStyle: { color: '#9A9484', fontSize: 10 } }),
      series: series.map((s: any, i: number) => ({
        name: s.fund_name,
        type: 'line',
        symbol: 'none',
        smooth: true,
        lineStyle: { width: i === 0 ? 2.2 : 1.5, color: PALETTE[i % PALETTE.length] },
        itemStyle: { color: PALETTE[i % PALETTE.length] },
        data: s.points.map((p: any) => p.index ?? p.nav_accum),
      })),
    }
  }, [cmp.data])

  const radarOption = useMemo(() => {
    const items = cmp.data?.items || []
    if (!items.length) return null
    const dims = [
      { key: 'range_ret', name: '区间收益', invert: false },
      { key: 'ret_1y', name: '近1年收益', invert: false },
      { key: 'ann_vol_1y', name: '波动控制', invert: true },
      { key: 'max_drawdown_1y', name: '回撤控制', invert: true },
      { key: 'peer_percentile', name: '同类分位', invert: false },
      { key: 'total_fee_pct', name: '费率优势', invert: true },
    ]
    const norm = (k: string, invert: boolean, v: number) => {
      const vals = items.map((i: any) => Number(i[k])).filter((n: number) => !Number.isNaN(n))
      if (!vals.length || v === null || v === undefined) return 0
      const min = Math.min(...vals)
      const max = Math.max(...vals)
      if (max === min) return 60
      const p = ((v - min) / (max - min)) * 100
      return invert ? 100 - p : p
    }
    return {
      tooltip: {},
      legend: { top: 0, itemWidth: 8, itemHeight: 8 },
      radar: {
        indicator: dims.map((d) => ({ name: d.name, max: 100 })),
        radius: '62%',
        center: ['50%', '56%'],
        axisName: { color: '#7A7468', fontSize: 10 },
        splitLine: { lineStyle: { color: '#E7E1D2' } },
        splitArea: { areaStyle: { color: ['#FBF9F3', '#FFFFFF'] } },
        axisLine: { lineStyle: { color: '#E7E1D2' } },
      },
      series: [
        {
          type: 'radar',
          symbolSize: 3,
          data: items.map((i: any, idx: number) => ({
            name: i.fund_name,
            value: dims.map((d) => Math.round(norm(d.key, d.invert, i[d.key]))),
            lineStyle: { width: 1.4, color: PALETTE[idx % PALETTE.length] },
            itemStyle: { color: PALETTE[idx % PALETTE.length] },
            areaStyle: { color: PALETTE[idx % PALETTE.length], opacity: 0.08 },
          })),
        },
      ],
    }
  }, [cmp.data])

  const mgrBarOption = useMemo(() => {
    const items = mcmp.data?.items || []
    if (!items.length) return null
    return {
      grid: { top: 26, left: 56, right: 16, bottom: 24 },
      tooltip: { trigger: 'axis' },
      legend: { top: 0 },
      xAxis: xAxis(items.map((i: any) => i.manager_name), { boundaryGap: true, axisLabel: { fontSize: 10, color: '#3C4045' } }),
      yAxis: yAxis({ name: '亿元', nameTextStyle: { color: '#9A9484', fontSize: 10 } }),
      series: [
        { name: '总规模', type: 'bar', barWidth: 18, itemStyle: { color: '#1E3A5F' }, data: items.map((i: any) => i.aum_yi) },
        { name: '非货币规模', type: 'bar', barWidth: 18, itemStyle: { color: '#0B5B47' }, data: items.map((i: any) => i.non_money_aum_yi) },
      ],
    }
  }, [mcmp.data])

  const mixOption = useMemo(() => {
    const items = mcmp.data?.items || []
    const cats = mcmp.data?.categories || []
    if (!items.length) return null
    return {
      grid: { top: 26, left: 56, right: 16, bottom: 24 },
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      legend: { top: 0 },
      xAxis: xAxis(items.map((i: any) => i.manager_name), { boundaryGap: true, axisLabel: { fontSize: 10, color: '#3C4045' } }),
      yAxis: yAxis({ name: '亿元', nameTextStyle: { color: '#9A9484', fontSize: 10 } }),
      series: cats.map((c: any, idx: number) => ({
        name: c.category_name,
        type: 'bar',
        stack: 'mix',
        barWidth: 22,
        itemStyle: { color: PALETTE[idx % PALETTE.length] },
        data: items.map((i: any) => {
          const mix = i.category_mix
          if (Array.isArray(mix)) return mix.find((x: any) => x.category_code === c.category_code)?.aum_yi ?? 0
          return mix?.[c.category_code] ?? 0
        }),
      })),
    }
  }, [mcmp.data])

  const addFund = (f: any) => {
    if (ids.includes(f.fund_id) || ids.length >= 5) return
    setIds([...ids, f.fund_id])
    setKw('')
    setResults([])
  }

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="Scenario B · 同业对比"
        hint={{
          title: '选择可比对象，而不是把所有产品放在一起排名',
          body: '对比前先确认可比性：同类分组、同一统计截止日、同一收益口径（复权累计净值区间收益）。',
          points: ['同类按二级分类划分，跨类只做要素展示', '分类不一致时系统给出提示，不做跨类排名', '同一产品的不同份额按代表份额参与对比'],
        }}
        meta={[{ label: '统计截止', value: dayLabel(statDate) }]}
        right={
          <Tabs
            items={[
              { key: 'funds', label: '产品对比' },
              { key: 'managers', label: '管理人对比' },
            ]}
            value={tab}
            onChange={setTab}
          />
        }
      />

      {tab === 'funds' ? (
        <>
          <Card eyebrow="对比选择器" title={`已选 ${ids.length} / 5 只产品`} note="支持按名称/代码搜索；同一产品的不同份额按代表份额（优先 A 类）参与对比。">
            <div className="flex flex-wrap items-start gap-4">
              <div className="relative w-full max-w-[340px]">
                <input
                  value={kw}
                  onChange={(e) => setKw(e.target.value)}
                  placeholder="输入基金名称或代码，如「消费」「005800」"
                  className="w-full border border-line bg-surface px-2.5 py-1.5 text-[12px] focus:border-accent focus:outline-none"
                />
                {results.length > 0 && (
                  <div className="absolute left-0 top-full z-20 mt-1 max-h-[260px] w-full overflow-y-auto border border-line bg-surface shadow-lg">
                    {results.map((r) => (
                      <button key={r.fund_id} onClick={() => addFund(r)} className="flex w-full items-center justify-between gap-2 border-b border-line/60 px-2.5 py-1.5 text-left text-[11px] last:border-0 hover:bg-[#FBF9F3]">
                        <span className="min-w-0">
                          <span className="block truncate text-ink-2">{r.fund_name}</span>
                          <span className="num text-[9.5px] text-muted">{r.fund_code} · {r.category_name} · {r.manager_name}</span>
                        </span>
                        <span className="num shrink-0 text-muted">{fmt(r.aum_yi, 1)} 亿</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <div className="flex flex-1 flex-wrap items-center gap-1.5">
                {ids.map((id) => {
                  const it = cmp.data?.items?.find((x: any) => x.fund_id === id)
                  return (
                    <span key={id} className="chip">
                      <span className="max-w-[190px] truncate">{it?.fund_name || id}</span>
                      <button className="text-muted hover:text-brick" onClick={() => setIds(ids.filter((x) => x !== id))}>×</button>
                    </span>
                  )
                })}
                {ids.length === 0 && <span className="text-[11px] text-muted">尚未选择产品，可使用搜索框添加。</span>}
                {ids.length > 0 && (
                  <button className="btn btn-ghost text-[10.5px]" onClick={() => setIds([])}>清空</button>
                )}
              </div>
            </div>
          </Card>

          {cmp.error && <ErrorBox error={cmp.error} />}

          {ids.length === 0 ? (
            <Card eyebrow="示例" title="快速开始" note="从产品池勾选，或直接点击下列常用对比组合。">
              <div className="flex flex-wrap gap-2">
                {['EQUITY', 'HYBRID', 'BOND'].map((c) => (
                  <button key={c} className="btn text-[11px]" onClick={() => nav(`/funds?category=${c}&stat_date=${statDate}`)}>
                    浏览 {meta?.categories.find((x: any) => x.category_code === c)?.category_name} 产品池
                  </button>
                ))}
              </div>
            </Card>
          ) : cmp.loading && !cmp.data ? (
            <Loading text="正在计算可比性" />
          ) : cmp.data ? (
            <>
              {(cmp.data.warnings || []).length > 0 && (
                <div className="border border-gold/40 bg-gold/10 px-4 py-2.5">
                  <div className="flex items-center gap-2 text-[11px] font-medium text-[#7A5E22]">
                    <Badge tone="gold">可比性提示</Badge>
                    <span>{cmp.data.comparable ? '可对比，但存在差异项' : '不可直接排名'}</span>
                  </div>
                  <ul className="mt-1 space-y-0.5">
                    {cmp.data.warnings.map((w: any, i: number) => (
                      <li key={i} className="text-[11px] leading-relaxed text-[#7A5E22]/90">· {w.message || w}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="flex flex-wrap items-center gap-2 border-y border-line bg-[#FBF9F3] px-3 py-2">
                <span className="text-[10px] uppercase tracking-[0.12em] text-muted">可比性</span>
                <Badge tone="neutral">同类：{(cmp.data.items || [])[0]?.sub_category || '—'}</Badge>
                <Badge tone="neutral">区间：{cmp.data.start} → {cmp.data.end}</Badge>
                <Badge tone="neutral">收益口径：复权累计净值</Badge>
                <Badge tone="neutral">{cmp.data.items?.length || 0} 只产品</Badge>
                {cmp.data.comparable ? <Badge tone="accent">可直接比较</Badge> : <Badge tone="gold">存在差异项</Badge>}
              </div>

              <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
                <Card className="xl:col-span-2" eyebrow="B4 · 净值归一化对比" title={`${cmp.data.start} → ${cmp.data.end}，期初=100`} note={cmp.data.caliber}>
                  {navOption ? <Chart option={navOption as any} height={310} /> : <Empty />}
                </Card>
                <Card eyebrow="B4 · 多维对比" title="收益 / 风险 / 费率" note="各维度按所选产品内归一化到 0-100，仅用于相对比较，不代表绝对评分。">
                  {radarOption ? <Chart option={radarOption as any} height={310} /> : <Empty />}
                </Card>
              </div>

              <PeerScatter items={cmp.data.items || []} />

              <Card eyebrow="AI 研究" title="同业对比解读" note="AI 仅在可比性约束内组织已计算指标；跨分类不做收益排名。">
                <AIInsight
                  scene="compare_funds"
                  params={{ fund_ids: ids, start: cmp.data.start, end: cmp.data.end }}
                  label="生成对比解读"
                />
              </Card>

              <Card
                eyebrow="B5 · 指标对比"
                title="关键指标横向对照"
                note="收益口径统一：复权累计净值，同一区间与截止日。"
                right={
                  <div className="flex flex-wrap items-center gap-1.5">
                    {[
                      { key: 'range_ret', label: '区间收益' },
                      { key: 'aum_yi', label: '规模' },
                      { key: 'max_drawdown_1y', label: '最大回撤' },
                    ].map((sopt) => (
                      <button
                        key={sopt.key}
                        className={`chip ${sort.key === sopt.key ? 'border-accent text-accent' : ''}`}
                        onClick={() => setSort((cur) => ({ key: sopt.key, dir: cur.key === sopt.key && cur.dir === 'desc' ? 'asc' : 'desc' }))}
                      >
                        {sopt.label} {sort.key === sopt.key ? (sort.dir === 'desc' ? '↓' : '↑') : ''}
                      </button>
                    ))}
                  </div>
                }
              >
                <div className="scroll-thin overflow-x-auto">
                  <table className="w-full table-dense min-w-[860px]">
                    <thead>
                      <tr>
                        <th className="w-[132px]">指标</th>
                        {sortedItems.map((i: any) => (
                          <th key={i.fund_id} className="text-right">
                            <div className="max-w-[160px] truncate">{i.fund_name}</div>
                            <div className="num text-[9.5px] font-normal normal-case tracking-normal text-muted">{i.fund_code}</div>
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      <Row label="一级 / 二级分类" items={sortedItems} render={(i) => <span className="text-[11px] text-ink-2">{i.category_name}<span className="text-muted"> · {i.sub_category}</span></span>} />
                      <Row label="管理人" items={sortedItems} render={(i) => <span className="text-[11px] text-muted">{i.manager_name}</span>} />
                      <Row label="规模(亿元)" items={sortedItems} render={(i) => <NumCell v={i.aum_yi} />} />
                      <Row label="区间收益" items={sortedItems} render={(i) => <Delta value={i.range_ret} />} />
                      <Row label="近1年收益" items={sortedItems} render={(i) => <Delta value={i.ret_1y} />} />
                      <Row label="年初至今" items={sortedItems} render={(i) => <Delta value={i.ret_ytd} />} />
                      <Row label="年化波动" items={sortedItems} render={(i) => <NumCell v={i.ann_vol_1y} unit="%" />} />
                      <Row label="最大回撤" items={sortedItems} render={(i) => <NumCell v={i.max_drawdown_1y} unit="%" />} />
                      <Row label="同类排名" items={sortedItems} render={(i) => <span className="num">{i.peer_rank}<span className="text-muted">/{i.peer_count}</span></span>} />
                      <Row label="同类分位" items={sortedItems} render={(i) => <NumCell v={i.peer_percentile} unit="%" />} />
                      <Row label="综合费率" items={sortedItems} render={(i) => <NumCell v={i.total_fee_pct} unit="%" />} />
                      <Row label="成立日" items={sortedItems} render={(i) => <span className="num text-[11px]">{i.inception_date}</span>} />
                      <Row label="成立年限" items={sortedItems} render={(i) => <span className="num text-[11px]">{ageYears(i.inception_date, cmp.data?.end)}</span>} />
                      <Row label="规模分层" items={sortedItems} render={(i) => <span className="text-[11px] text-ink-2">{scaleBucket(i.aum_yi)}</span>} />
                    </tbody>
                  </table>
                </div>
                <CaliberNote>{cmp.data.caliber}</CaliberNote>
              </Card>
            </>
          ) : null}
        </>
      ) : (
        <>
          <Card eyebrow="对比选择器" title={`已选 ${mids.length} / 5 家管理人`} note="管理人规模为样本口径，样本外产品未计入。">
            <div className="flex flex-wrap items-center gap-1.5">
              {(meta?.managers || []).map((m: any) => {
                const on = mids.includes(m.manager_id)
                return (
                  <button
                    key={m.manager_id}
                    onClick={() => {
                      if (!on && mids.length >= 5) return
                      toggleMgr(m.manager_id)
                      setMids(getMgrSel())
                    }}
                    className={`border px-2 py-0.5 text-[11px] transition-colors ${
                      on ? 'border-accent bg-accent text-white' : 'border-line bg-surface text-ink-2 hover:border-accent'
                    } ${!on && mids.length >= 5 ? 'cursor-not-allowed opacity-40' : ''}`}
                  >
                    {m.manager_name}
                  </button>
                )
              })}
              {mids.length > 0 && <button className="btn btn-ghost text-[10.5px]" onClick={() => { clearSel('managers'); setMids([]) }}>清空</button>}
            </div>
          </Card>

          {mcmp.error && <ErrorBox error={mcmp.error} />}
          {mids.length === 0 ? (
            <Card eyebrow="提示" title="选择 2-5 家管理人开始对比" note="可按规模、产品数、平均费率、平均近1年收益等维度横向比较。">
              <Empty text="尚未选择管理人" />
            </Card>
          ) : mcmp.loading && !mcmp.data ? (
            <Loading text="正在读取管理人指标" />
          ) : mcmp.data ? (
            <>
              <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                <Card eyebrow="B6 · 规模对比" title="总规模与非货币规模" note={mcmp.data.note}>
                  {mgrBarOption ? <Chart option={mgrBarOption as any} height={300} /> : <Empty />}
                </Card>
                <Card eyebrow="B6 · 业务结构" title="分类规模构成" note="堆叠为该管理人各一级分类规模，可判断业务侧重点。">
                  {mixOption ? <Chart option={mixOption as any} height={300} /> : <Empty />}
                </Card>
              </div>

              <Card eyebrow="B7 · 管理人指标" title="规模、产品供给与费率/收益">
                <div className="scroll-thin overflow-x-auto">
                  <table className="w-full table-dense min-w-[720px]">
                    <thead>
                      <tr>
                        <th>管理人</th>
                        <th className="text-right">排名</th>
                        <th className="text-right">总规模(亿元)</th>
                        <th className="text-right">非货币(亿元)</th>
                        <th className="text-right">样本份额</th>
                        <th className="text-right">产品数</th>
                        <th className="text-right">近12月新发</th>
                        <th className="text-right">平均综合费率</th>
                        <th className="text-right">平均近1年收益</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(mcmp.data.items || []).map((m: any) => (
                        <tr key={m.manager_id} className="cursor-pointer" onClick={() => nav(`/managers/${m.manager_id}?stat_date=${statDate}`)}>
                          <td className="text-ink-2">{m.manager_name}</td>
                          <td className="num text-right">{m.rank}</td>
                          <td className="text-right"><NumCell v={m.aum_yi} /></td>
                          <td className="text-right"><NumCell v={m.non_money_aum_yi} /></td>
                          <td className="text-right"><NumCell v={m.market_share_pct} unit="%" /></td>
                          <td className="num text-right">{m.fund_count}</td>
                          <td className="num text-right">{m.new_funds_12m}</td>
                          <td className="text-right"><NumCell v={m.avg_total_fee_pct} unit="%" /></td>
                          <td className="text-right"><Delta value={m.avg_ret_1y} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <CaliberNote>{mcmp.data.note}</CaliberNote>
              </Card>
            </>
          ) : null}
        </>
      )}
    </div>
  )
}

function ageYears(inception: string | null | undefined, end: string | null | undefined) {
  if (!inception || !end) return '—'
  const a = new Date(inception).getTime()
  const b = new Date(end).getTime()
  if (!Number.isFinite(a) || !Number.isFinite(b) || b < a) return '—'
  const y = (b - a) / (365.25 * 24 * 3600 * 1000)
  return `${fmt(y, 1)} 年`
}

function scaleBucket(aum: number | null | undefined) {
  if (aum === null || aum === undefined || !Number.isFinite(Number(aum))) return '—'
  const v = Number(aum)
  if (v < 2) return '微型 (<2亿)'
  if (v < 10) return '小型 (2–10亿)'
  if (v < 50) return '中型 (10–50亿)'
  if (v < 200) return '大型 (50–200亿)'
  return '超大型 (≥200亿)'
}

function Row({ label, items, render }: { label: string; items: any[]; render: (i: any) => React.ReactNode }) {
  return (
    <tr>
      <td className="text-[11px] text-muted">{label}</td>
      {items.map((i) => (
        <td key={i.fund_id} className="text-right">{render(i)}</td>
      ))}
    </tr>
  )
}
