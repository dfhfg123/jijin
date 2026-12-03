import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../lib/api'
import { useApi } from '../lib/useApi'
import { useDash } from '../lib/store'
import Chart, { PALETTE, xAxis, yAxis } from '../components/Chart'
import { Badge, CaliberNote, Card, Delta, DrillLink, Empty, ErrorBox, Loading, NumCell, PageHeader, Segmented, Tabs } from '../components/ui'
import { aum, dayLabel, fmt, fmtInt } from '../lib/format'

export default function Research() {
  const { statDate, months, category } = useDash()
  const nav = useNavigate()
  const rawTab = new URLSearchParams(location.search).get('tab') || 'type'
  const [tab, setTab] = useState(['type', 'growth', 'managers'].includes(rawTab) ? rawTab : 'type')
  const [focus, setFocus] = useState(category !== 'all' ? category : 'EQUITY')
  const [period, setPeriod] = useState('ytd')

  const setTabSafe = (k: string) => {
    setTab(k)
    const u = new URL(location.href)
    u.searchParams.set('tab', k)
    history.replaceState(null, '', u)
  }

  const cmp = useApi(() => api.categoryCompare({ stat_date: statDate, months }), [statDate, months])
  const contrib = useApi(() => api.contribution({ period_type: period, stat_date: statDate }), [statDate, period])
  const flow = useApi(() => api.marketFlow({ stat_date: statDate, months: Math.min(months, 24) }), [statDate, months])
  const trend = useApi(() => api.categoryTrend({ category: focus, months, stat_date: statDate }), [focus, months, statDate])
  const managers = useApi(() => api.managers({ stat_date: statDate, limit: 60 }), [statDate])
  const [mq, setMq] = useState('')
  const [msort, setMsort] = useState('non_money_aum_yi')

  const mixOption = useMemo(() => {
    const items = cmp.data?.structure?.items || []
    if (!items.length) return null
    return {
      grid: { top: 32, left: 50, right: 46, bottom: 24 },
      legend: { data: ['规模（亿元）', '数量（只）'], top: 0 },
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      xAxis: xAxis(items.map((i: any) => i.category_name), { boundaryGap: true, axisLabel: { interval: 0, fontSize: 10, color: '#7A7468' } }),
      yAxis: [
        yAxis({ name: '亿元', nameTextStyle: { color: '#9A9484', fontSize: 10 } }),
        yAxis({ name: '只', nameTextStyle: { color: '#9A9484', fontSize: 10 }, splitLine: { show: false } }),
      ],
      series: [
        {
          name: '规模（亿元）',
          type: 'bar',
          barWidth: 26,
          data: items.map((i: any) => i.aum_yi),
          itemStyle: { color: '#0B5B47' },
          label: { show: true, position: 'top', fontSize: 10, color: '#3C4045', formatter: (p: any) => fmtInt(p.value) },
        },
        {
          name: '数量（只）',
          type: 'line',
          yAxisIndex: 1,
          symbol: 'circle',
          symbolSize: 7,
          lineStyle: { width: 1.4, color: '#B5502F' },
          itemStyle: { color: '#B5502F' },
          data: items.map((i: any) => i.fund_count),
        },
      ],
    }
  }, [cmp.data])

  const focusOption = useMemo(() => {
    const s = trend.data?.trend?.categories?.[0]?.series || []
    if (!s.length) return null
    return {
      grid: { top: 30, left: 46, right: 40, bottom: 24 },
      tooltip: { trigger: 'axis' },
      legend: { show: false },
      xAxis: xAxis(s.map((d: any) => d.stat_date), { axisLabel: { fontSize: 10, color: '#7A7468', formatter: (d: string) => d.slice(2, 7) } }),
      yAxis: [yAxis({ name: '亿元', nameTextStyle: { color: '#9A9484', fontSize: 10 } }), yAxis({ show: false })],
      series: [
        {
          name: '规模',
          type: 'line',
          smooth: true,
          symbol: 'none',
          lineStyle: { width: 2.2, color: '#0B5B47' },
          areaStyle: { color: 'rgba(11,91,71,0.09)' },
          data: s.map((d: any) => d.aum_yi),
        },
        {
          name: '数量',
          type: 'bar',
          yAxisIndex: 1,
          barWidth: 6,
          itemStyle: { color: 'rgba(169,138,75,0.55)' },
          data: s.map((d: any) => d.fund_count),
        },
      ],
    }
  }, [trend.data])

  const contribOption = useMemo(() => {
    const items = contrib.data?.items || []
    if (!items.length) return null
    return {
      grid: { top: 20, left: 50, right: 16, bottom: 26 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        formatter: (ps: any[]) => {
          const it = items[ps[0].dataIndex]
          return `${it.category_name}<br/>变化量 ${fmt(it.delta_aum, 2)} 亿元<br/>贡献率 ${fmt(it.contribution_pct, 2)}%<br/>变化幅度 ${fmt(it.growth_pct, 2)}%`
        },
      },
      xAxis: xAxis(items.map((i: any) => i.category_name), { boundaryGap: true, axisLabel: { interval: 0, fontSize: 10, color: '#7A7468' } }),
      yAxis: yAxis({ name: '亿元', nameTextStyle: { color: '#9A9484', fontSize: 10 } }),
      series: [
        {
          type: 'bar',
          barWidth: 30,
          data: items.map((i: any) => ({
            value: i.delta_aum,
            itemStyle: { color: i.delta_aum >= 0 ? '#0B5B47' : '#B5502F' },
          })),
          label: { show: true, position: 'top', fontSize: 10, color: '#3C4045', formatter: (p: any) => fmt(p.value, 0) },
        },
      ],
    }
  }, [contrib.data])

  const flowOption = useMemo(() => {
    const items = flow.data?.items || []
    if (!items.length) return null
    return {
      grid: { top: 30, left: 52, right: 16, bottom: 26 },
      tooltip: { trigger: 'axis', valueFormatter: (v: number) => `${fmt(v, 2)} 亿元` },
      legend: { top: 0 },
      xAxis: xAxis(items[0]?.series?.map((p: any) => p.stat_date) || [], {
        axisLabel: { fontSize: 10, color: '#7A7468', formatter: (d: string) => d.slice(2, 7) },
      }),
      yAxis: yAxis({ name: '亿元', nameTextStyle: { color: '#9A9484', fontSize: 10 } }),
      series: items.map((it: any, idx: number) => ({
        name: it.category_name,
        type: 'line',
        smooth: true,
        symbol: 'none',
        lineStyle: { width: 1.6, color: PALETTE[idx % PALETTE.length] },
        itemStyle: { color: PALETTE[idx % PALETTE.length] },
        data: (it.series || []).map((p: any) => p.inflow_yi),
      })),
    }
  }, [flow.data])

  const rankBarOption = useMemo(() => {
    const items = (managers.data?.items || []).slice(0, 20).reverse()
    if (!items.length) return null
    return {
      grid: { left: 8, right: 48, top: 4, bottom: 4, containLabel: true },
      tooltip: { trigger: 'item', formatter: (p: any) => `${items[p.dataIndex].manager_name}<br/>非货币规模 ${fmt(items[p.dataIndex].non_money_aum_yi, 2)} 亿元` },
      xAxis: { type: 'value', show: false },
      yAxis: { type: 'category', data: items.map((i: any) => i.manager_name), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { fontSize: 10, color: '#3C4045' } },
      series: [{ type: 'bar', barWidth: 8, data: items.map((i: any) => i.non_money_aum_yi), itemStyle: { color: '#1E3A5F' } }],
    }
  }, [managers.data])

  if (cmp.error) return <ErrorBox error={cmp.error} />
  if (cmp.loading && !cmp.data) return <Loading text="正在读取专题指标" />

  const cm = cmp.data || {}
  const filteredManagers = (managers.data?.items || [])
    .filter((m: any) => !mq || m.manager_name.includes(mq))
    .slice()
    .sort((a: any, b: any) => (b[msort] || 0) - (a[msort] || 0))

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="Scenario A · 市场专题"
        hint={{
          title: '行业增长从哪里来，谁在改变竞争格局？',
          body: '以「分类 → 增长贡献 → 管理人」三层递进拆解市场规模变化：先看哪类产品在扩张，再看增长由谁贡献，最后定位到具体管理人与产品。',
          points: ['A1 规模结构与数量分布', 'A2 增长贡献与估算资金流', 'A3 管理人格局与集中度'],
        }}
        meta={[
          { label: '统计截止', value: dayLabel(cm.stat_date) },
          { label: '口径', value: '分类合计可加总', mono: false },
        ]}
      />

      <Tabs
        items={[
          { key: 'type', label: 'A1 · 产品类型结构' },
          { key: 'growth', label: 'A2 · 增长与资金流' },
          { key: 'managers', label: 'A3 · 管理人格局' },
        ]}
        value={tab}
        onChange={setTabSafe}
      />

      {tab === 'type' && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-5">
            <Card
              className="xl:col-span-3"
              eyebrow="A1 · 分类规模与数量"
              title="六类产品的规模与数量分布"
              note="柱为期末规模（左轴，亿元），线为产品数量（右轴，只）。点击柱体下钻到该分类产品池。"
              right={<DrillLink to={`/funds?stat_date=${statDate}`}>产品池</DrillLink>}
            >
              {mixOption ? (
                <Chart option={mixOption as any} height={300} onClick={(p: any) => {
                  const it = (cm.structure?.items || [])[p.dataIndex]
                  if (it?.drill) nav(it.drill + `&stat_date=${statDate}`)
                }} />
              ) : <Empty />}
              <CaliberNote>{cm.structure?.legacy ? cm.structure.note : '规模占比合计 100%；QDII/港股通为区域标签，不参与分类加总，避免重复计算。'}</CaliberNote>
            </Card>

            <Card
              className="xl:col-span-2"
              eyebrow="A1 · 分类趋势"
              title={cm.structure?.legacy ? '旧口径不提供六分类趋势' : `${trend.data?.structure_item?.category_name || ''} 规模与数量趋势`}
              note={cm.structure?.legacy ? '请切换到 2025-11 及以后统计期查看六分类趋势。' : '点击下方分类切换；规模为期末值，数量为主产品口径。'}
            >
              {cm.structure?.legacy ? (
                <Empty text="所选统计期为封闭式/开放式旧口径，六分类趋势从 2025-11 起可用" />
              ) : (
                <>
                  <div className="mb-2 flex flex-wrap gap-1">
                    {(cm.structure?.items || []).map((i: any) => (
                      <button
                        key={i.category_code}
                        onClick={() => setFocus(i.category_code)}
                        className={`border px-2 py-0.5 text-[10.5px] ${focus === i.category_code ? 'border-accent bg-accent text-white' : 'border-line bg-surface text-ink-2 hover:border-accent'}`}
                      >
                        {i.category_name}
                      </button>
                    ))}
                  </div>
                  {focusOption ? <Chart option={focusOption as any} height={246} /> : <Loading />}
                  <div className="mt-2 grid grid-cols-3 gap-2 border-t border-line pt-2">
                    <MiniStat label="本期规模" value={aum(trend.data?.structure_item?.aum_yi).text} unit={aum(trend.data?.structure_item?.aum_yi).unit} />
                    <MiniStat label="规模占比" value={fmt(trend.data?.structure_item?.share_pct, 2)} unit="%" />
                    <MiniStat label="产品数量" value={fmtInt(trend.data?.structure_item?.fund_count)} unit="只" />
                  </div>
                </>
              )}
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
            <Card eyebrow="A1 · 二级分类" title="分类内部的二级结构" note="样本产品按二级分类计数，可判断该分类的产品供给密度。" className="xl:col-span-1">
              {trend.data ? (
                <>
                  <div className="space-y-2">
                    {trend.data!.sub_category_mix.map((s: any) => {
                      const max = Math.max(...trend.data!.sub_category_mix.map((x: any) => x.count))
                      return (
                        <div key={s.name}>
                          <div className="flex justify-between text-[11px]">
                            <span className="text-ink-2">{s.name}</span>
                            <span className="num text-muted">{s.count} 只</span>
                          </div>
                          <div className="mt-1 h-1.5 bg-[#EEEADF]">
                            <div className="h-full bg-accent/70" style={{ width: `${(s.count / max) * 100}%` }} />
                          </div>
                        </div>
                      )
                    })}
                  </div>
                  <CaliberNote>二级分类来自产品发行文件的主分类字段，经别名归一后落库。</CaliberNote>
                </>
              ) : <Loading />}
            </Card>

            <Card
              className="xl:col-span-2"
              eyebrow="A1 · 分类明细"
              title="规模、占比与环比"
              note="点击行进入产品池，查看该分类下的具体产品与同类排名。"
            >
              <div className="scroll-thin max-h-[300px] overflow-y-auto">
                <table className="w-full table-dense">
                  <thead>
                    <tr>
                      <th>分类</th>
                      <th className="text-right">规模(亿元)</th>
                      <th className="text-right">占比</th>
                      <th className="text-right">环比</th>
                      <th className="text-right">数量(只)</th>
                      <th className="text-right">份额数</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(cm.structure?.items || []).map((i: any) => (
                      <tr key={i.category_code} className={i.drill ? 'cursor-pointer' : ''} onClick={() => i.drill && nav(i.drill + `&stat_date=${statDate}`)}>
                        <td className="text-ink-2">
                          <span className="mr-1.5 inline-block h-1.5 w-1.5 align-middle" style={{ background: PALETTE[(cm.structure.items.findIndex((x: any) => x.category_code === i.category_code)) % PALETTE.length] }} />
                          {i.category_name}
                        </td>
                        <td className="text-right"><NumCell v={i.aum_yi} /></td>
                        <td className="text-right"><NumCell v={i.share_pct} unit="%" /></td>
                        <td className="text-right"><Delta value={i.mom_pct} /></td>
                        <td className="num text-right">{fmtInt(i.fund_count)}</td>
                        <td className="num text-right text-muted">{fmtInt(i.share_count)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          </div>
        </div>
      )}

      {tab === 'growth' && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <Card
              eyebrow="A2 · 增量拆解"
              title="分类规模变化贡献"
              note="贡献率 = 该分类规模变化 / 全市场同期规模变化。全市场为负增长时，贡献率符号需结合变化量解读。"
              right={
                <Segmented
                  items={[
                    { key: 'mom', label: '环比' },
                    { key: 'qoq', label: '近一季' },
                    { key: 'ytd', label: '年初至今' },
                    { key: 'yoy', label: '同比' },
                  ]}
                  value={period}
                  onChange={setPeriod}
                />
              }
            >
              {contribOption ? <Chart option={contribOption as any} height={290} /> : <Loading />}
              <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line pt-2 text-[10.5px] text-muted">
                <span>区间 <span className="num text-ink-2">{contrib.data?.period_start}</span> → <span className="num text-ink-2">{contrib.data?.period_end}</span></span>
                <span>全市场变化 <span className={`num ${(contrib.data?.total_delta || 0) >= 0 ? 'text-accent' : 'text-brick'}`}>{fmt(contrib.data?.total_delta, 2)}</span> 亿元</span>
              </div>
            </Card>

            <Card eyebrow="A2 · 估算资金流" title={`分类累计净申购（估算${flow.data?.frequency === 'quarter' ? ' · 季度' : ''}）`} note={`${flow.data?.frequency === 'quarter' ? '样本为季度披露，所选区间约含 2–4 个季度；' : ''}按申购/赎回份额估算，非官方申赎数据；货币基金受申赎与收益结转双重影响，请单独解读。`}>
              {flowOption ? <Chart option={flowOption as any} height={290} /> : <Loading />}
              <div className="mt-2 flex items-center justify-between border-t border-line pt-2 text-[10.5px] text-muted">
                <span>区间 <span className="num text-ink-2">{flow.data?.period?.start}</span> → <span className="num text-ink-2">{flow.data?.period?.end}</span></span>
                <span>合计 <span className="num text-ink-2">{fmt(flow.data?.total_yi, 2)}</span> 亿元</span>
              </div>
              <CaliberNote>{flow.data?.caliber}</CaliberNote>
            </Card>
          </div>

          <Card eyebrow="A2 · 贡献明细" title="分类规模变化与贡献拆解" note="贡献率之和约等于 100%（存在四舍五入误差）。">
            <table className="w-full table-dense">
              <thead>
                <tr>
                  <th>分类</th>
                  <th className="text-right">期初(亿元)</th>
                  <th className="text-right">期末(亿元)</th>
                  <th className="text-right">变化量</th>
                  <th className="text-right">变化率</th>
                  <th className="text-right">贡献率</th>
                  <th className="text-right">估算净申购(亿元)</th>
                </tr>
              </thead>
              <tbody>
                {(contrib.data?.items || []).map((i: any) => {
                  const f = (flow.data?.items || []).find((x: any) => x.category_code === i.category_code)
                  return (
                    <tr key={i.category_code} className="cursor-pointer" onClick={() => nav(`/funds?category=${i.category_code}&stat_date=${statDate}`)}>
                      <td>{i.category_name}</td>
                      <td className="text-right"><NumCell v={i.aum_start} /></td>
                      <td className="text-right"><NumCell v={i.aum_end} /></td>
                      <td className="text-right"><NumCell v={i.delta_aum} sign /></td>
                      <td className="text-right"><NumCell v={i.growth_pct} unit="%" sign /></td>
                      <td className="text-right"><NumCell v={i.contribution_pct} unit="%" sign /></td>
                      <td className="text-right"><NumCell v={f?.inflow_yi} sign /></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            <CaliberNote>{contrib.data?.note}</CaliberNote>
          </Card>
        </div>
      )}

      {tab === 'managers' && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-5">
            <Card className="xl:col-span-2" eyebrow="A3 · 规模排名" title="管理人非货币规模 TOP 20" note="样本口径；点击柱体进入管理人详情。" >
              {rankBarOption ? (
                <Chart option={rankBarOption as any} height={480} onClick={(p: any) => {
                  const it = (managers.data?.items || []).slice(0, 20).reverse()[p.dataIndex]
                  if (it) nav(`/managers/${it.manager_id}?stat_date=${statDate}`)
                }} />
              ) : <Loading />}
            </Card>

            <Card
              className="xl:col-span-3"
              eyebrow="A3 · 管理人明细"
              title={`${managers.data?.meta?.total_managers ?? '—'} 家管理人的规模与份额`}
              note={managers.data?.meta?.caliber}
              right={
                <div className="flex items-center gap-2">
                  <input
                    value={mq}
                    onChange={(e) => setMq(e.target.value)}
                    placeholder="搜索管理人"
                    className="w-[130px] border border-line bg-surface px-2 py-1 text-[11px] focus:border-accent focus:outline-none"
                  />
                  <DrillLink to="/peers?tab=managers">对比</DrillLink>
                </div>
              }
            >
              <div className="scroll-thin max-h-[470px] overflow-y-auto">
                <table className="w-full table-dense">
                  <thead>
                    <tr>
                      <th className="w-10">#</th>
                      <th>管理人</th>
                      <th className="text-right">非货币规模(亿元)</th>
                      <th className="text-right">总规模(亿元)</th>
                      <th className="text-right">产品数</th>
                      <th className="text-right">样本份额</th>
                      <th className="text-right">排名变化</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredManagers.map((m: any) => (
                      <tr key={m.manager_id} className="cursor-pointer" onClick={() => nav(`/managers/${m.manager_id}?stat_date=${statDate}`)}>
                        <td className="num text-muted">{m.rank}</td>
                        <td className="text-ink-2">{m.manager_name}</td>
                        <td className="text-right"><NumCell v={m.non_money_aum_yi} /></td>
                        <td className="text-right"><NumCell v={m.aum_yi} /></td>
                        <td className="num text-right">{m.fund_count}</td>
                        <td className="text-right"><NumCell v={m.market_share_pct} unit="%" /></td>
                        <td className="text-right">
                          {m.rank_change ? (
                            <Badge tone={m.rank_change > 0 ? 'accent' : 'brick'}>
                              {m.rank_change > 0 ? '↑' : '↓'} {Math.abs(m.rank_change)}
                            </Badge>
                          ) : <span className="text-[11px] text-muted">持平</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <CaliberNote>排名按非货币规模；榜单仅覆盖纳入明细样本的产品，样本外规模不计入。</CaliberNote>
            </Card>
          </div>
        </div>
      )}
    </div>
  )
}

function MiniStat({ label, value, unit }: { label: string; value: React.ReactNode; unit?: string }) {
  return (
    <div>
      <div className="text-[10px] uppercase tracking-[0.12em] text-muted">{label}</div>
      <div className="mt-0.5 flex items-baseline gap-1">
        <span className="num text-[15px] text-ink">{value}</span>
        <span className="text-[9.5px] text-muted">{unit}</span>
      </div>
    </div>
  )
}
