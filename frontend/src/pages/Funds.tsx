import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, exportUrl } from '../lib/api'
import { useApi } from '../lib/useApi'
import { useDash } from '../lib/store'
import { clearSel, getFundSel, toggleFund } from '../lib/compare'
import { Badge, CaliberNote, Card, Delta, Empty, ErrorBox, Loading, NumCell, PageHeader, Select } from '../components/ui'
import { aum, dayLabel, fmt, fmtInt } from '../lib/format'

const COLS: { key: string; label: string; align?: string; sort?: string }[] = [
  { key: 'fund_name', label: '基金 / 代码' },
  { key: 'category_name', label: '分类' },
  { key: 'manager_name', label: '管理人' },
  { key: 'aum_yi', label: '规模(亿元)', align: 'text-right', sort: 'aum_yi' },
  { key: 'net_inflow_yi', label: '估算净申购', align: 'text-right', sort: 'net_inflow_yi' },
  { key: 'ret_1m', label: '近1月', align: 'text-right', sort: 'ret_1m' },
  { key: 'ret_ytd', label: '年初至今', align: 'text-right', sort: 'ret_ytd' },
  { key: 'ret_1y', label: '近1年', align: 'text-right', sort: 'ret_1y' },
  { key: 'ann_vol_1y', label: '年化波动', align: 'text-right', sort: 'ann_vol_1y' },
  { key: 'max_drawdown_1y', label: '最大回撤', align: 'text-right', sort: 'max_drawdown_1y' },
  { key: 'peer', label: '同类排名', align: 'text-right', sort: 'peer_percentile' },
  { key: 'total_fee_pct', label: '综合费率', align: 'text-right', sort: 'total_fee_pct' },
]

export default function Funds() {
  const { statDate, category, setCategory, manager, setManager, meta } = useDash()
  const nav = useNavigate()
  const [q, setQ] = useState('')
  const [sort, setSort] = useState('aum_yi')
  const [order, setOrder] = useState('desc')
  const [page, setPage] = useState(1)
  const [size, setSize] = useState(20)
  const [sel, setSel] = useState<string[]>(getFundSel())

  useEffect(() => {
    const h = () => setSel(getFundSel())
    window.addEventListener('compare-change', h)
    return () => window.removeEventListener('compare-change', h)
  }, [])

  const { data, error, loading } = useApi(
    () => api.funds({ q, category, manager_id: manager, sort, order, page, size, stat_date: statDate }),
    [q, category, manager, sort, order, page, size, statDate],
  )

  const cats = useMemo(() => meta?.categories || [], [meta])
  const totalPages = data ? Math.max(1, Math.ceil(data.total / size)) : 1

  const onSort = (k?: string) => {
    if (!k) return
    if (sort === k) setOrder(order === 'desc' ? 'asc' : 'desc')
    else {
      setSort(k)
      setOrder('desc')
    }
    setPage(1)
  }

  const summary = data?.items?.length
    ? {
        aum: data.items.reduce((s: number, i: any) => s + (i.aum_yi || 0), 0),
        inflow: data.items.reduce((s: number, i: any) => s + (i.net_inflow_yi || 0), 0),
        avg1y: data.items.reduce((s: number, i: any) => s + (i.ret_1y || 0), 0) / data.items.length,
        pos: data.items.filter((i: any) => (i.ret_1y || 0) > 0).length,
      }
    : null

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="产品研究 · Product Research"
        hint={{
          title: '哪些产品在扩张，资金在往哪里去？',
          body: '从全市场产品池出发，按规模、估算净申购与业绩筛选，再下钻到单只产品的规模轨迹、同类排名与费率结构。',
          points: ['产品数量与规模均为主产品口径，A/C 类份额不重复计数', '估算净申购 = 份额变动 × 上期复权净值，不是官方资金流', '业绩为复权累计净值区间收益，同一截止日'],
        }}
        meta={[{ label: '统计截止', value: dayLabel(statDate) }]}
      />
      <div className="card px-4 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative">
            <input
              value={q}
              onChange={(e) => {
                setQ(e.target.value)
                setPage(1)
              }}
              placeholder="搜索基金名称 / 代码"
              className="w-[220px] border border-line bg-surface px-2.5 py-1.5 text-[12px] focus:border-accent focus:outline-none"
            />
          </div>
          <Select
            value={category}
            onChange={(v) => {
              setCategory(v)
              setPage(1)
            }}
            width={140}
            options={[
              { value: 'all', label: '全部一级分类' },
              ...cats.map((c: any) => ({ value: c.category_code, label: c.category_name })),
            ]}
          />
          <Select
            value={manager}
            onChange={(v) => {
              setManager(v)
              setPage(1)
            }}
            width={196}
            searchable
            options={[
              { value: '', label: '全部管理人' },
              ...(meta?.managers || []).map((m: any) => ({ value: m.manager_id, label: m.manager_name })),
            ]}
          />
          <div className="ml-auto flex items-center gap-2">
            <a className="btn text-[11px]" href={exportUrl('/reports/export/funds', { category, manager_id: manager, kw: q, fmt: 'xlsx' })}>
              导出 Excel
            </a>
            <a className="btn text-[11px]" href={exportUrl('/reports/export/funds', { category, manager_id: manager, kw: q, fmt: 'csv' })}>
              导出 CSV
            </a>
          </div>
        </div>

        <div className="mt-3 grid grid-cols-2 gap-4 border-t border-line pt-3 md:grid-cols-4">
          <Sum label="筛选结果" value={fmtInt(data?.total)} unit="只" note={`涉及 ${data?.distinct_managers ?? '—'} 家管理人`} />
          <Sum label="当前页规模合计" value={summary ? aum(summary.aum).text : '—'} unit={summary ? aum(summary.aum).unit : ''} note="仅当前页 20 行合计" />
          <Sum label="当前页平均近1年收益" value={summary ? fmt(summary.avg1y, 2) : '—'} unit="%" note="等权平均，非规模加权" tone={summary && summary.avg1y < 0 ? 'text-brick' : undefined} />
          <Sum label="当前页正收益产品" value={summary ? `${summary.pos}/${data?.items.length}` : '—'} unit="只" note="近1年区间收益 > 0" />
        </div>
      </div>

      {error && <ErrorBox error={error} />}

      <Card
        eyebrow="B · 产品池"
        title={`${dayLabel(statDate)} 基金明细`}
        note={data?.caliber}
        right={
          <div className="flex items-center gap-2 text-[11px] text-muted">
            {loading && <span>读取中…</span>}
            <span>共 <span className="num text-ink-2">{fmtInt(data?.total)}</span> 只</span>
          </div>
        }
      >
        <div className="scroll-thin overflow-x-auto">
          <table className="w-full table-dense min-w-[1120px]">
            <thead>
              <tr>
                <th className="w-8">选</th>
                {COLS.map((c) => (
                  <th
                    key={c.key}
                    className={`${c.align || ''} ${c.sort ? 'cursor-pointer select-none hover:text-ink-2' : ''}`}
                    onClick={() => onSort(c.sort)}
                  >
                    {c.label}
                    {sort === c.sort && <span className="ml-1 text-accent">{order === 'desc' ? '↓' : '↑'}</span>}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(data?.items || []).map((f: any) => (
                <tr key={f.fund_id} className="cursor-pointer" onClick={() => nav(`/funds/${f.fund_id}?stat_date=${statDate}`)}>
                  <td onClick={(e) => e.stopPropagation()}>
                    <button
                      onClick={() => toggleFund(f.fund_id)}
                      className={`flex h-4 w-4 items-center justify-center border text-[10px] ${
                        sel.includes(f.fund_id) ? 'border-accent bg-accent text-white' : 'border-line-strong text-transparent hover:border-accent'
                      }`}
                      title="加入同业对比"
                    >
                      ✓
                    </button>
                  </td>
                  <td className="max-w-[240px]">
                    <div className="truncate text-[12px] text-ink-2 hover:text-accent">{f.fund_name}</div>
                    <div className="num text-[10px] text-muted">
                      {f.fund_code} · {f.inception_date?.slice(0, 4)} 年成立 {f.is_index ? '· 指数' : ''} {f.region !== '境内' ? `· ${f.region}` : ''}
                    </div>
                  </td>
                  <td>
                    <div className="text-[11px] text-ink-2">{f.category_name}</div>
                    <div className="text-[10px] text-muted">{f.sub_category}</div>
                  </td>
                  <td className="max-w-[110px] truncate text-[11px] text-muted">{f.manager_name}</td>
                  <td className="text-right"><NumCell v={f.aum_yi} /></td>
                  <td className="text-right"><NumCell v={f.net_inflow_yi} sign /></td>
                  <td className="text-right"><Delta value={f.ret_1m} /></td>
                  <td className="text-right"><Delta value={f.ret_ytd} /></td>
                  <td className="text-right"><Delta value={f.ret_1y} /></td>
                  <td className="text-right"><NumCell v={f.ann_vol_1y} unit="%" /></td>
                  <td className="text-right"><NumCell v={f.max_drawdown_1y} unit="%" /></td>
                  <td className="text-right">
                    {f.peer_rank ? (
                      <span className="num text-[11px] text-ink-2">
                        {f.peer_rank}<span className="text-muted">/{f.peer_count}</span>
                      </span>
                    ) : <span className="text-muted">—</span>}
                    {f.peer_percentile !== null && f.peer_percentile !== undefined && (
                      <div className="ml-auto mt-0.5 h-1 w-12 bg-[#EEEADF]">
                        <div className="h-full bg-navy/70" style={{ width: `${Math.min(100, f.peer_percentile)}%` }} />
                      </div>
                    )}
                  </td>
                  <td className="text-right"><NumCell v={f.total_fee_pct} unit="%" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {!loading && !data?.items?.length && <Empty />}

        <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3 text-[11px] text-muted">
          <div className="flex items-center gap-2">
            <span>每页</span>
            <Select
              value={String(size)}
              onChange={(v) => { setSize(Number(v)); setPage(1) }}
              size="sm"
              width={78}
              options={[20, 50, 100].map((n) => ({ value: String(n), label: String(n) }))}
            />
            <span className="num">第 {page} / {totalPages} 页</span>
          </div>
          <div className="flex items-center gap-1.5">
            <button className="btn btn-ghost" disabled={page <= 1} onClick={() => setPage(1)}>首页</button>
            <button className="btn btn-ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>上一页</button>
            <button className="btn btn-ghost" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>下一页</button>
          </div>
        </div>
        <CaliberNote>
          规模为各份额规模加总、期末披露值；收益为复权累计净值区间收益，同类=同一二级分类；估算净申购=份额变动×期初复权净值，非官方资金流。
        </CaliberNote>
      </Card>

      {sel.length > 0 && (
        <div className="fixed bottom-6 right-8 z-30 flex items-center gap-3 border border-accent bg-ink px-4 py-2.5 text-f4 text-white shadow-[0_10px_30px_rgba(20,23,26,0.3)]">
          <span className="text-[11px] text-[#D8D3C6]">已选 <span className="num text-white">{sel.length}</span> / 5 只产品</span>
          <div className="flex gap-1">
            {sel.map((id) => (
              <Badge key={id} tone="neutral">{id.replace('F0', '')}</Badge>
            ))}
          </div>
          <button className="border border-accent bg-accent px-3 py-1 text-[11px]" onClick={() => nav(`/peers?tab=funds&ids=${sel.join(',')}`)}>
            前往同业对比
          </button>
          <button className="text-[11px] text-[#B9B2A2] hover:text-white" onClick={() => clearSel('funds')}>
            清空
          </button>
        </div>
      )}
    </div>
  )
}

function Sum({ label, value, unit, note, tone }: { label: string; value: React.ReactNode; unit?: string; note?: string; tone?: string }) {
  return (
    <div>
      <div className="text-[10px] uppercase tracking-[0.12em] text-muted">{label}</div>
      <div className="mt-0.5 flex items-baseline gap-1">
        <span className={`num text-[16px] ${tone || 'text-ink'}`}>{value}</span>
        <span className="text-[9.5px] text-muted">{unit}</span>
      </div>
      {note && <div className="text-[9.5px] text-muted">{note}</div>}
    </div>
  )
}
