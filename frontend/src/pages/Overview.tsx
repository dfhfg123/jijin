import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../lib/api'
import { useApi } from '../lib/useApi'
import { useDash } from '../lib/store'
import Chart, { PALETTE, xAxis, yAxis } from '../components/Chart'
import { AIInsight } from '../components/AIInsight'
import { Badge, CaliberNote, Card, Delta, DrillLink, Empty, ErrorBox, Loading, NumCell, PageHeader, Segmented, Stat, Tabs } from '../components/ui'
import { aum, dayLabel, fmt, fmtInt, pct, deltaTone } from '../lib/format'

export default function Overview() {
  const { statDate, months, setMonths, category, manager, meta } = useDash()
  const nav = useNavigate()
  const [metric, setMetric] = useState('aum_yi')
  const [trendMode, setTrendMode] = useState('aum')
  const [dynTab, setDynTab] = useState('cat')

  const { data, error, loading } = useApi(() => api.overview({ stat_date: statDate }), [statDate])
  const dynamics = useApi(() => api.dynamics({ stat_date: statDate }), [statDate])
  const insight = useApi(() => api.insight({ scenario: 'market', stat_date: statDate, period_type: 'ytd' }), [statDate])

  const trendOption = useMemo(() => {
    const total = data?.trend?.total || []
    const cats = data?.trend?.categories || []
    if (!total.length) return null
    const dates = total.map((t: any) => t.stat_date)
    if (trendMode === 'aum') {
      return {
        grid: { top: 34, left: 46, right: 16 },
        tooltip: { trigger: 'axis', valueFormatter: (v: number) => `${fmt(v, 2)} 亿元` },
        legend: { show: true, top: 0 },
        xAxis: xAxis(dates, { axisLabel: { color: '#7A7468', fontSize: 10, formatter: (d: string) => d.slice(2, 7) } }),
        yAxis: yAxis({ name: '亿元', nameTextStyle: { color: '#9A9484', fontSize: 10 }, axisLabel: { formatter: (v: number) => fmtInt(v / 10000) + '万' } }),
        series: [
          ...cats
            .filter((c: any) => c.series.length)
            .map((c: any) => ({
              name: c.category_name,
              type: 'line',
              smooth: true,
              symbol: 'none',
              lineStyle: { width: 1.1, opacity: 0.85 },
              data: dates.map((d: string) => {
                const hit = c.series.find((s: any) => s.stat_date === d)
                return hit ? hit.aum_yi : null
              }),
            })),
          {
            name: '全市场合计',
            type: 'line',
            smooth: true,
            symbol: 'circle',
            symbolSize: 4,
            lineStyle: { width: 2.6, color: '#14171A' },
            itemStyle: { color: '#14171A' },
            areaStyle: { color: 'rgba(20,23,26,0.05)' },
            data: total.map((t: any) => t.aum_yi),
            z: 5,
          },
        ],
      }
    }
    return {
      grid: { top: 34, left: 46, right: 16 },
      tooltip: { trigger: 'axis', valueFormatter: (v: number) => `${fmtInt(v)} 只` },
      xAxis: xAxis(dates, { axisLabel: { color: '#7A7468', fontSize: 10, formatter: (d: string) => d.slice(2, 7) } }),
      yAxis: yAxis({ name: '只', nameTextStyle: { color: '#9A9484', fontSize: 10 } }),
      series: [
        {
          name: '基金数量（主产品口径）',
          type: 'line',
          smooth: true,
          symbol: 'none',
          lineStyle: { width: 2.2, color: '#1E3A5F' },
          itemStyle: { color: '#1E3A5F' },
          areaStyle: { color: 'rgba(30,58,95,0.07)' },
          data: total.map((t: any) => t.fund_count),
        },
      ],
    }
  }, [data, trendMode])

  const donutOption = useMemo(() => {
    const items = data?.structure?.items || []
    if (!items.length) return null
    return {
      tooltip: {
        trigger: 'item',
        formatter: (p: any) =>
          `${p.name}<br/>${metric === 'aum_yi' ? fmt(p.value, 2) + ' 亿元' : fmtInt(p.value) + ' 只'}<br/>占比 ${p.percent}%`,
      },
      series: [
        {
          type: 'pie',
          radius: ['54%', '80%'],
          center: ['50%', '46%'],
          avoidLabelOverlap: true,
          itemStyle: { borderColor: '#FFFFFF', borderWidth: 2 },
          label: { show: false },
          labelLine: { show: false },
          data: items.map((i: any, idx: number) => ({
            name: i.category_name,
            value: metric === 'aum_yi' ? i.aum_yi : i.fund_count,
            itemStyle: { color: PALETTE[idx % PALETTE.length] },
            category: i.category_code,
            drill: i.drill,
          })),
        },
      ],
    }
  }, [data, metric])

  const rankOption = useMemo(() => {
    const items = (data?.top_managers || []).slice().reverse()
    if (!items.length) return null
    return {
      grid: { left: 8, right: 46, top: 6, bottom: 6, containLabel: true },
      tooltip: {
        trigger: 'item',
        formatter: (p: any) => {
          const it = items[p.dataIndex]
          return `${it.manager_name}<br/>非货币规模 ${fmt(it.non_money_aum_yi, 2)} 亿元<br/>样本份额 ${fmt(it.market_share_pct, 2)}%`
        },
      },
      xAxis: { type: 'value', show: false },
      yAxis: {
        type: 'category',
        data: items.map((i: any) => i.manager_name),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: '#3C4045', fontSize: 11 },
      },
      series: [
        {
          type: 'bar',
          data: items.map((i: any) => i.non_money_aum_yi),
          barWidth: 10,
          itemStyle: { color: '#0B5B47' },
          label: { show: true, position: 'right', formatter: (p: any) => fmt(p.value, 0), color: '#7A7468', fontSize: 10, fontFamily: 'SF Mono, Menlo, monospace' },
        },
      ],
    }
  }, [data])

  if (error) return <ErrorBox error={error} />
  if (loading && !data) return <Loading text="正在读取市场总览" />

  const sample = data?.sample || {}
  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="Scenario A · 市场总览"
        hint={{
          title: '全市场规模、结构与格局现在处于什么位置？',
          body: '先用核心指标确认市场规模与增速，再看分类结构与集中度，最后下钻到分类、管理人与具体产品。',
          points: ['市场级指标为行业统计口径，与产品明细样本分开计算', '规模为期末披露值，非实时规模', '基金数量按主产品归并，A/C 类不重复计数'],
        }}
        meta={[
          { label: '统计截止', value: dayLabel(data?.stat_date) },
          { label: '覆盖', value: `${meta?.sample?.coverage_pct ?? '—'}% 样本规模`, mono: false },
        ]}
      />

      {/* KPI */}
      <div className="grid grid-cols-2 gap-px border border-line bg-line md:grid-cols-3 xl:grid-cols-6">
        {(data?.kpis || []).map((k: any, i: number) => {
          const isAum = k.unit === '亿元'
          const val = isAum ? aum(k.value) : { text: k.key === 'fund_count' || k.key === 'manager_count' ? fmtInt(k.value) : fmt(k.value, 2), unit: k.unit, full: '' }
          const clickable = !!k.drill
          return (
            <div
              key={k.key}
              onClick={() => clickable && nav(k.drill)}
              className={`rise group relative bg-surface px-3.5 py-3 ${clickable ? 'cursor-pointer hover:bg-[#FBF9F3]' : ''}`}
              style={{ animationDelay: `${i * 40}ms` }}
            >
              <div className="flex items-start justify-between">
                <span className="text-[10.5px] leading-tight text-muted">{k.label}</span>
                {clickable && <span className="text-2xs text-line-strong group-hover:text-accent">↗</span>}
              </div>
              <div className="mt-1.5 flex items-baseline gap-1">
                <span className={`num text-[22px] leading-none ${k.highlight ? 'text-accent' : 'text-ink'}`}>{val.text}</span>
                <span className="text-[10px] text-muted">{val.unit}</span>
              </div>
              <div className="mt-1.5 flex items-center gap-2 text-[10.5px]">
                {k.mom_pct !== null && k.mom_pct !== undefined ? (
                  <>
                    <span className="text-muted">环比</span>
                    <Delta value={k.mom_pct} />
                  </>
                ) : (
                  <span className="text-muted">{k.caliber}</span>
                )}
              </div>
              {k.mom_pct !== null && k.mom_pct !== undefined && (
                <div className="mt-0.5 truncate text-[9.5px] text-muted">{k.caliber}</div>
              )}
            </div>
          )
        })}
      </div>

      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 px-1 text-[10.5px] text-muted">
        <span>统计截止 <span className="num text-ink-2">{dayLabel(data?.stat_date)}</span></span>
        <span>数据更新 <span className="num text-ink-2">{data?.data_updated_at?.slice(0, 16)}</span></span>
        <span>跟踪样本 <span className="num text-ink-2">{fmtInt(sample.tracked_fund_count ?? sample.fund_count)}</span> 只主产品 / <span className="num text-ink-2">{fmtInt(sample.tracked_share_count ?? sample.share_count)}</span> 个份额；最新季度有规模 <span className="num text-ink-2">{fmtInt(sample.fund_count)}</span> 只，覆盖 <span className="num text-ink-2">{sample.coverage_pct}%</span></span>
        <span className="ml-auto">样本内近 3 个月新成立 <span className="num text-ink-2">{data?.new_established_3m}</span> 只 · 样本内募集期 <span className="num text-ink-2">{data?.in_issue_count}</span> 只</span>
      </div>

      {(category !== 'all' || manager) && (
        <div className="flex flex-wrap items-center gap-2 border border-line bg-[#FAF8F3] px-3 py-1.5 text-[10.5px] text-muted">
          <Badge tone="gold">筛选提示</Badge>
          <span>市场总览始终展示全市场行业口径，不受分类/管理人筛选影响。</span>
          {category !== 'all' && (
            <button className="text-accent hover:underline" onClick={() => nav(`/research?tab=type&category=${category}`)}>
              查看「{meta?.categories?.find((c: any) => c.category_code === category)?.category_name || category}」专题 →
            </button>
          )}
          {manager && (
            <button className="text-accent hover:underline" onClick={() => nav(`/managers/${manager}`)}>
              查看该管理人详情 →
            </button>
          )}
        </div>
      )}

      {/* Trend + Structure */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Card
          className="xl:col-span-2"
          eyebrow="B · 市场规模变化趋势"
          title="近 24 个月规模与数量变化"
          note="行业统计口径只到分类合计，产品级明细为样本。规模单位为亿元；悬停查看每期数值。"
          right={
            <div className="flex items-center gap-2">
              <Segmented
                items={[
                  { key: 'aum', label: '规模' },
                  { key: 'count', label: '数量' },
                ]}
                value={trendMode}
                onChange={setTrendMode}
              />
              <Segmented
                items={[
                  { key: '6', label: '6M' },
                  { key: '12', label: '12M' },
                  { key: '24', label: '24M' },
                ]}
                value={String(months)}
                onChange={(k) => setMonths(Number(k))}
              />
            </div>
          }
          delay={40}
        >
          {trendOption ? <Chart option={trendOption as any} height={300} /> : <Empty />}
          <CaliberNote>
            基金数量按主产品归并（A/C 类不重复计数）；规模为期末披露值，非实时规模。分类合计与全市场合计均来自同一口径，可直接相加。
          </CaliberNote>
        </Card>

        <Card
          eyebrow="C · 基金市场结构"
          title={`${dayLabel(data?.stat_date)} 分类结构`}
          note={data?.structure?.legacy ? '旧口径（封闭式/开放式）结构，不提供分类钻取。' : '点击环形图任一分类，可下钻到该分类的产品明细。'}
          right={
            <Segmented
              items={[
                { key: 'aum_yi', label: '规模' },
                { key: 'fund_count', label: '数量' },
              ]}
              value={metric}
              onChange={setMetric}
            />
          }
          delay={80}
        >
          {donutOption ? (
            <Chart
              option={donutOption as any}
              height={246}
              onClick={(p: any) => p?.data?.drill && nav(p.data.drill + `&stat_date=${statDate}`)}
            />
          ) : (
            <Empty />
          )}
          <div className="mt-1 grid grid-cols-2 gap-x-3 gap-y-1">
            {(data?.structure?.items || []).map((i: any, idx: number) => (
              <button
                key={i.category_code}
                onClick={() => i.drill && nav(i.drill + `&stat_date=${statDate}`)}
                className={`group flex items-center justify-between gap-2 border-b border-line/60 py-1 text-left last:border-0 ${i.drill ? '' : 'cursor-default'}`}
              >
                <span className="flex min-w-0 items-center gap-1.5">
                  <span className="h-1.5 w-1.5 shrink-0" style={{ background: PALETTE[idx % PALETTE.length] }} />
                  <span className="truncate text-[11px] text-ink-2 group-hover:text-accent">{i.category_name}</span>
                </span>
                <span className="num shrink-0 text-[11px] text-muted">{fmt(i.share_pct, 1)}%</span>
              </button>
            ))}
          </div>
          {data?.structure?.legacy && <CaliberNote>{data.structure.note}</CaliberNote>}
        </Card>
      </div>

      {/* Manager + Dynamics */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-5">
        <Card
          className="xl:col-span-2"
          eyebrow="D · 管理人竞争格局"
          title="非货币规模 TOP 10（样本口径）"
          note={`TOP10 合计样本份额 ${fmt(data?.manager_meta?.top10_share_pct, 1)}%，点击进入管理人分析。`}
          right={<DrillLink to="/research?tab=managers">全部管理人</DrillLink>}
          delay={120}
        >
          {rankOption ? (
            <Chart option={rankOption as any} height={286} onClick={(p: any) => {
              const it = (data?.top_managers || []).slice().reverse()[(p as any).dataIndex]
              if (it) nav(`/managers/${it.manager_id}?stat_date=${statDate}`)
            }} />
          ) : (
            <Empty />
          )}
          <CaliberNote>管理人规模基于产品明细样本（不含未纳入样本产品），仅用于结构对比；与官方行业统计的管理人规模存在差额。</CaliberNote>
        </Card>

        <Card
          className="xl:col-span-3"
          eyebrow="E · 市场动态"
          title="可由数据验证的当期变化"
          note="只展示可复算的事实项，不生成未经数据验证的市场点评。"
          right={
            <Tabs
              items={[
                { key: 'cat', label: '类型', count: dynamics.data?.category_growth?.length },
                { key: 'new', label: '新成立', count: dynamics.data?.new_established?.length },
                { key: 'rank', label: '排名变动', count: dynamics.data?.rank_changes?.length },
                { key: 'scale', label: '规模异动', count: dynamics.data?.scale_moves?.length },
              ]}
              value={dynTab}
              onChange={setDynTab}
            />
          }
          delay={160}
        >
          <div className="scroll-thin h-[286px] overflow-y-auto">
            {dynTab === 'cat' && (
              <table className="w-full table-dense">
                <thead>
                  <tr>
                    <th>分类</th>
                    <th className="text-right">环比规模</th>
                    <th className="text-right">变化量(亿元)</th>
                    <th className="text-right">贡献率</th>
                    <th className="text-right">变化率</th>
                  </tr>
                </thead>
                <tbody>
                  {(dynamics.data?.category_growth || []).map((c: any) => (
                    <tr key={c.category_code}>
                      <td>
                        <button className="text-ink-2 hover:text-accent" onClick={() => nav(`/funds?category=${c.category_code}&stat_date=${statDate}`)}>
                          {c.category_name}
                        </button>
                      </td>
                      <td className="num text-right">{fmt(c.aum_end, 2)}</td>
                      <td className="text-right"><NumCell v={c.delta_aum} sign /></td>
                      <td className="text-right"><NumCell v={c.contribution_pct} unit="%" /></td>
                      <td className="text-right"><NumCell v={c.growth_pct} unit="%" sign /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {dynTab === 'new' && (
              <table className="w-full table-dense">
                <thead>
                  <tr>
                    <th>基金名称</th>
                    <th>分类</th>
                    <th className="text-right">成立日</th>
                    <th className="text-right">募集规模(亿元)</th>
                  </tr>
                </thead>
                <tbody>
                  {(dynamics.data?.new_established || []).map((f: any) => (
                    <tr key={f.issue_id}>
                      <td className="max-w-[220px] truncate">
                        <button className="hover:text-accent" onClick={() => nav(`/funds/${f.fund_id}`)}>{f.fund_name}</button>
                      </td>
                      <td className="text-[11px] text-muted">{f.category_name}</td>
                      <td className="num text-right">{dayLabel(f.establish_date)}</td>
                      <td className="text-right"><NumCell v={f.raised_amount_yi} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {dynTab === 'rank' && (
              <table className="w-full table-dense">
                <thead>
                  <tr>
                    <th>管理人</th>
                    <th className="text-right">本期排名</th>
                    <th className="text-right">上期排名</th>
                    <th className="text-right">变动</th>
                    <th className="text-right">非货币规模(亿元)</th>
                  </tr>
                </thead>
                <tbody>
                  {(dynamics.data?.rank_changes || []).map((m: any) => (
                    <tr key={m.manager_id}>
                      <td>
                        <button className="hover:text-accent" onClick={() => nav(`/managers/${m.manager_id}`)}>{m.manager_name}</button>
                      </td>
                      <td className="num text-right">{m.rank}</td>
                      <td className="num text-right text-muted">{m.prev_rank}</td>
                      <td className="text-right">
                        <Badge tone={(m.rank_change || 0) > 0 ? 'accent' : 'brick'}>
                          {(m.rank_change || 0) > 0 ? '↑' : '↓'} {Math.abs(m.rank_change)}
                        </Badge>
                      </td>
                      <td className="text-right"><NumCell v={m.non_money_aum_yi} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {dynTab === 'scale' && (
              <table className="w-full table-dense">
                <thead>
                  <tr>
                    <th>基金</th>
                    <th>管理人</th>
                    <th className="text-right">期初(亿元)</th>
                    <th className="text-right">规模变化</th>
                    <th className="text-right">变化率</th>
                  </tr>
                </thead>
                <tbody>
                  {(dynamics.data?.scale_moves || []).map((f: any) => (
                    <tr key={f.fund_id}>
                      <td className="max-w-[200px] truncate">
                        <button className="hover:text-accent" onClick={() => nav(`/funds/${f.fund_id}`)}>{f.fund_name}</button>
                      </td>
                      <td className="max-w-[110px] truncate text-[11px] text-muted">{f.manager_name}</td>
                      <td className="text-right"><NumCell v={f.prev_aum} /></td>
                      <td className="text-right"><NumCell v={f.delta} sign /></td>
                      <td className="text-right"><NumCell v={f.delta_pct} unit="%" sign /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {!dynamics.data && <Loading />}
          </div>
          <CaliberNote>{dynamics.data?.note}</CaliberNote>
        </Card>
      </div>

      {/* Insight */}
      <Card
        eyebrow="研究速读 · 可追溯结论"
        title={insight.data?.title || '市场全景速读'}
        note={`全部结论由已落库指标复算生成，标注数据截止日 ${dayLabel(insight.data?.stat_date)}。`}
        right={<DrillLink to="/reports">导出与留存</DrillLink>}
        delay={200}
      >
        {insight.data ? (
          <ol className="space-y-2">
            {insight.data.bullets.map((b: any, i: number) => (
              <li key={i} className="flex gap-2.5">
                <span className="num mt-[1px] shrink-0 text-2xs text-muted">{String(i + 1).padStart(2, '0')}</span>
                <p className="text-[12px] leading-relaxed text-ink-2">{b.text}</p>
              </li>
            ))}
          </ol>
        ) : (
          <Loading />
        )}
        <div className="mt-3 border-t border-line pt-3">
          <AIInsight scene="market" params={{ stat_date: statDate, period_type: 'ytd' }} label="AI 研究解读" />
        </div>
        <CaliberNote>{insight.data?.caliber} · {insight.data?.disclaimer}</CaliberNote>
      </Card>
    </div>
  )
}
