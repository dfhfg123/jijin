import { useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, exportUrl } from '../lib/api'
import { useApi } from '../lib/useApi'
import { useDash } from '../lib/store'
import { getFundSel, toggleFund } from '../lib/compare'
import Chart, { xAxis, yAxis } from '../components/Chart'
import RiskPanel from '../components/RiskPanel'
import { AIInsight } from '../components/AIInsight'
import { Badge, CaliberNote, Card, Delta, Empty, ErrorBox, Loading, NumCell, Segmented } from '../components/ui'
import { aum, dayLabel, fmt, fmtInt } from '../lib/format'

export default function FundDetail() {
  const { fundId = '' } = useParams()
  const [sp] = useSearchParams()
  const nav = useNavigate()
  const { statDate } = useDash()
  const [range, setRange] = useState('3y')
  const [sel, setSel] = useState(getFundSel())

  const { data: raw, error, loading } = useApi(() => api.fund(fundId, { stat_date: sp.get('stat_date') || statDate }), [fundId, sp.get('stat_date'), statDate])
  const data: any = raw

  const navOption = useMemo(() => {
    if (!data?.nav?.length) return null
    const cut = range === '1y' ? 52 : range === '3y' ? 156 : 9999
    const pts = data.nav.slice(-cut)
    return {
      grid: { top: 20, left: 48, right: 16, bottom: 24 },
      tooltip: { trigger: 'axis', valueFormatter: (v: number) => fmt(v, 4) },
      xAxis: xAxis(pts.map((p: any) => p.nav_date), { axisLabel: { fontSize: 10, color: '#7A7468', formatter: (d: string) => d.slice(2, 7) } }),
      yAxis: yAxis({ scale: true, name: '复权净值', nameTextStyle: { color: '#9A9484', fontSize: 10 } }),
      series: [
        {
          name: '复权累计净值',
          type: 'line',
          symbol: 'none',
          smooth: true,
          lineStyle: { width: 1.8, color: '#0B5B47' },
          areaStyle: { color: 'rgba(11,91,71,0.08)' },
          data: pts.map((p: any) => p.nav_accum),
          markLine: {
            silent: true,
            symbol: 'none',
            lineStyle: { color: '#C3BCA9', type: 'dashed' },
            label: { formatter: '期初', fontSize: 9, color: '#9A9484' },
            data: [{ yAxis: pts[0]?.nav_accum }],
          },
        },
      ],
    }
  }, [data, range])

  const scaleOption = useMemo(() => {
    const h = data?.scale_history || []
    if (!h.length) return null
    return {
      grid: { top: 26, left: 46, right: 44, bottom: 24 },
      tooltip: { trigger: 'axis' },
      legend: { top: 0 },
      xAxis: xAxis(h.map((p: any) => p.stat_date), { axisLabel: { fontSize: 10, color: '#7A7468', formatter: (d: string) => d.slice(2, 7) } }),
      yAxis: [
        yAxis({ name: '亿元', nameTextStyle: { color: '#9A9484', fontSize: 10 } }),
        yAxis({ name: '估算净申购', nameTextStyle: { color: '#9A9484', fontSize: 10 }, splitLine: { show: false } }),
      ],
      series: [
        {
          name: '规模',
          type: 'line',
          smooth: true,
          symbol: 'none',
          lineStyle: { width: 1.8, color: '#1E3A5F' },
          areaStyle: { color: 'rgba(30,58,95,0.08)' },
          data: h.map((p: any) => p.aum_yi),
        },
        {
          name: '估算净申购',
          type: 'bar',
          yAxisIndex: 1,
          barWidth: 7,
          data: h.map((p: any) => ({
            value: p.inflow,
            itemStyle: { color: (p.inflow || 0) >= 0 ? 'rgba(11,91,71,0.55)' : 'rgba(181,80,47,0.55)' },
          })),
        },
      ],
    }
  }, [data])

  if (error)
    return (
      <div className="space-y-3">
        <button className="btn" onClick={() => nav(-1)}>← 返回</button>
        <ErrorBox error={error} />
      </div>
    )
  if (loading && !data) return <Loading text="正在读取产品详情" />

  const f = data.fund
  const perf = data.perf || {}
  const primary = data.primary_share
  const pf = primary?.perf || perf
  const inSel = sel.includes(f.fund_id)

  return (
    <div className="space-y-4">
      {/* header */}
      <div className="card px-5 py-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-[10.5px] text-muted">
              <button className="hover:text-accent" onClick={() => nav(-1)}>← 产品池</button>
              <span className="text-line-strong">/</span>
              <span className="num">{f.fund_code}</span>
              <Badge tone={f.is_money_market ? 'gold' : 'neutral'}>{f.category_name}</Badge>
              <Badge tone="neutral">{f.sub_category}</Badge>
              {f.region !== '境内' && <Badge tone="navy">{f.region}</Badge>}
              {f.is_index && <Badge tone="navy">指数产品</Badge>}
            </div>
            <h2 className="mt-2 font-serif text-[24px] leading-tight text-ink">{f.fund_name}</h2>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-muted">
              <Link to={`/managers/${f.manager_id}?stat_date=${statDate}`} className="text-ink-2 hover:text-accent">
                {f.manager_name} ↗
              </Link>
              <span>成立 <span className="num">{f.inception_date}</span></span>
              <span>状态 <span className="text-ink-2">{f.status}</span></span>
              <span>代表份额 <span className="num text-ink-2">{primary?.share_name} ({primary?.share_class})</span></span>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button className={`btn text-[11px] ${inSel ? 'btn-primary' : ''}`} onClick={() => { toggleFund(f.fund_id); setSel(getFundSel()) }}>
              {inSel ? '✓ 已在对比' : '+ 加入对比'}
            </button>
            <a className="btn text-[11px]" href={exportUrl('/reports/export/nav', { fund_ids: f.fund_id })}>导出净值</a>
            <Link className="btn text-[11px]" to={`/peers?tab=funds&ids=${f.fund_id}`}>同类对比</Link>
          </div>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-px border border-line bg-line md:grid-cols-3 xl:grid-cols-6">
          <Cell label="产品规模" value={aum(perf.aum_yi ?? data.scale_history?.[data.scale_history.length - 1]?.aum_yi).text} unit={aum(0).unit} note="各份额合计 · 期末" />
          <Cell label="近1月" value={<Delta value={pf.ret_1m} />} note="复权净值区间" />
          <Cell label="年初至今" value={<Delta value={pf.ret_ytd} />} note={`截至 ${dayLabel(data.stat_date)}`} />
          <Cell label="近1年" value={<Delta value={pf.ret_1y} />} note="区间收益" />
          <Cell label="年化波动" value={fmt(pf.ann_vol_1y, 2)} unit="%" note="近1年周频年化" />
          <Cell label="最大回撤" value={fmt(pf.max_drawdown_1y, 2)} unit="%" note="近1年" />
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Card
          className="xl:col-span-2"
          eyebrow="净值走势"
          title={`${primary?.share_name || f.fund_name} 复权累计净值`}
          note={data.caliber?.perf}
          right={
            <Segmented
              items={[
                { key: '1y', label: '1 年' },
                { key: '3y', label: '3 年' },
                { key: 'all', label: '全部' },
              ]}
              value={range}
              onChange={setRange}
            />
          }
        >
          {navOption ? <Chart option={navOption as any} height={280} /> : <Empty text="无净值序列" />}
          <div className="mt-2 grid grid-cols-2 gap-3 border-t border-line pt-2 md:grid-cols-4">
            <KvMini k="成立以来" v={pf.ret_since_inception !== undefined ? `${fmt(pf.ret_since_inception, 2)}%` : '—'} />
            <KvMini k="近3月" v={`${fmt(pf.ret_3m, 2)}%`} tone={(pf.ret_3m || 0) >= 0 ? 'text-accent' : 'text-brick'} />
            <KvMini k="近6月" v={`${fmt(pf.ret_6m, 2)}%`} tone={(pf.ret_6m || 0) >= 0 ? 'text-accent' : 'text-brick'} />
            <KvMini k="同类分位" v={pf.peer_percentile !== undefined ? `${fmt(pf.peer_percentile, 1)}%` : '—'} />
          </div>
        </Card>

        <Card eyebrow="同类定位" title={`${pf.peer_group || f.sub_category} · 同类排名`} note="同类=同一二级分类；排名基于近1年区间收益，收益越高排名越前。">
          {pf.peer_rank ? (
            <div className="space-y-4">
              <div className="flex items-end justify-between">
                <div>
                  <div className="text-[10px] uppercase tracking-[0.14em] text-muted">Peer Rank</div>
                  <div className="mt-1 flex items-baseline gap-1">
                    <span className="num text-[34px] leading-none text-ink">{pf.peer_rank}</span>
                    <span className="num text-[12px] text-muted">/ {pf.peer_count}</span>
                  </div>
                </div>
                <div className="text-right">
                  <div className="text-[10px] uppercase tracking-[0.14em] text-muted">Percentile</div>
                  <div className="num mt-1 text-[20px] leading-none text-accent">{fmt(pf.peer_percentile, 1)}%</div>
                </div>
              </div>
              <div>
                <div className="h-2 w-full bg-[#EEEADF]">
                  <div className="h-full bg-accent" style={{ width: `${Math.min(100, Math.max(0, pf.peer_percentile || 0))}%` }} />
                </div>
                <div className="mt-1 flex justify-between text-[9.5px] text-muted"><span>后 50%</span><span>前 50%</span></div>
              </div>
              <div className="border-t border-line pt-3">
                <div className="mb-1.5 text-[10px] uppercase tracking-[0.12em] text-muted">同类规模前 10 产品</div>
                <div className="scroll-thin max-h-[168px] space-y-1.5 overflow-y-auto">
                  {(data.peers || []).map((p: any) => (
                    <Link key={p.fund_id} to={`/funds/${p.fund_id}`} className="flex items-center justify-between gap-2 border-b border-line/60 pb-1 text-[11px] last:border-0">
                      <span className="min-w-0 truncate text-ink-2 hover:text-accent">{p.fund_name}</span>
                      <span className="num shrink-0 text-muted">{p.peer_rank}/{p.peer_count}</span>
                      <span className={`num w-14 shrink-0 text-right ${(p.ret_1y || 0) >= 0 ? 'text-accent' : 'text-brick'}`}>{fmt(p.ret_1y, 1)}%</span>
                    </Link>
                  ))}
                </div>
              </div>
            </div>
          ) : <Empty text="该产品暂无可比同类样本" />}
        </Card>
      </div>

      <RiskPanel nav={data.nav || []} statDate={dayLabel(data.stat_date)} />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2" eyebrow="规模与资金" title="规模变化与估算净申购" note={data.caliber?.scale}>
          {scaleOption ? <Chart option={scaleOption as any} height={260} /> : <Empty />}
        </Card>

        <Card eyebrow="费率结构" title="各份额费率对比" note={data.caliber?.fee}>
          <div className="scroll-thin overflow-x-auto">
          <table className="w-full table-dense">
            <thead>
              <tr>
                <th>份额</th>
                <th className="text-right">规模</th>
                <th className="text-right">管理</th>
                <th className="text-right">托管</th>
                <th className="text-right">销服</th>
                <th className="text-right">申购</th>
              </tr>
            </thead>
            <tbody>
              {(data.shares || []).map((s: any) => (
                <tr key={s.share_id}>
                  <td>
                    <div className="text-ink-2">{s.share_name}</div>
                    <div className="num text-[10px] text-muted">{s.share_code} · {s.share_class} 类</div>
                  </td>
                  <td className="text-right"><NumCell v={s.aum_yi} /></td>
                  <td className="text-right"><NumCell v={s.mgmt_fee} unit="%" /></td>
                  <td className="text-right"><NumCell v={s.custody_fee} unit="%" /></td>
                  <td className="text-right"><NumCell v={s.sales_service_fee} unit="%" /></td>
                  <td className="text-right"><NumCell v={s.subscription_fee} unit="%" /></td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
          <CaliberNote>费率为年化费率；申购赎回费为单次费率。综合费率=管理费+托管费+销售服务费，不含一次性费用。</CaliberNote>
        </Card>
      </div>

      <Card eyebrow="AI 研究" title="产品画像与研究解读" note="AI 只使用下方可追溯指标；观点不构成投资建议。">
        <AIInsight scene="fund" params={{ fund_id: fundId, stat_date: data.stat_date }} label="生成产品解读" />
      </Card>

      <Card eyebrow="数据溯源" title="该产品的数据口径与来源" note="详情页全部指标均来自当前数据集，可回到数据中心复核。">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <div>
            <div className="label-eyebrow">规模口径</div>
            <p className="mt-1 text-[11px] leading-relaxed text-ink-2">{data.caliber?.scale}</p>
          </div>
          <div>
            <div className="label-eyebrow">业绩口径</div>
            <p className="mt-1 text-[11px] leading-relaxed text-ink-2">{data.caliber?.perf}</p>
          </div>
          <div>
            <div className="label-eyebrow">净值区间</div>
            <p className="num mt-1 text-[11px] leading-relaxed text-ink-2">{statDate} · {fmtInt(data.nav?.length)} 个净值点</p>
            <Link to="/datacenter" className="mt-1 inline-block text-[11px] text-accent hover:underline">前往数据中心 →</Link>
          </div>
        </div>
      </Card>
    </div>
  )
}

function Cell({ label, value, unit, note }: { label: string; value: React.ReactNode; unit?: string; note?: string }) {
  return (
    <div className="bg-surface px-3 py-2.5">
      <div className="text-[10px] uppercase tracking-[0.12em] text-muted">{label}</div>
      <div className="mt-1 flex items-baseline gap-1">
        <span className="num text-[17px] leading-none text-ink">{value}</span>
        {unit && <span className="text-[9.5px] text-muted">{unit}</span>}
      </div>
      {note && <div className="mt-1 text-[9.5px] text-muted">{note}</div>}
    </div>
  )
}

function KvMini({ k, v, tone = 'text-ink-2' }: { k: string; v: React.ReactNode; tone?: string }) {
  return (
    <div>
      <div className="text-[10px] text-muted">{k}</div>
      <div className={`num mt-0.5 text-[13px] ${tone}`}>{v}</div>
    </div>
  )
}
