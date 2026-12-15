import { useState } from 'react'
import { api, exportUrl } from '../lib/api'
import { getFundSel } from '../lib/compare'
import { useApi } from '../lib/useApi'
import { useDash } from '../lib/store'
import { AIInsight } from '../components/AIInsight'
import { Badge, CaliberNote, Card, ErrorBox, Loading, PageHeader } from '../components/ui'
import { dayLabel } from '../lib/format'

const SCENARIOS = [
  { key: 'market', label: 'A · 市场全景', question: '市场规模与结构发生了什么变化？变化由哪类产品贡献？' },
  { key: 'category', label: 'A · 分类专题', question: '某一类产品的增长是规模扩张还是数量扩张？资金在流入还是流出？' },
  { key: 'manager', label: 'A · 管理人格局', question: '管理人竞争格局是否变化？谁在上升、谁在下降？' },
  { key: 'peer', label: 'B · 同业对比', question: '在可比同类中，产品的收益、风险与费率处于什么位置？' },
]

export default function Reports() {
  const { statDate, category, manager, meta } = useDash()
  const [saved, setSaved] = useState<string | null>(null)
  const sel = getFundSel()
  const selIds = sel.join(',')

  const market = useApi(() => api.insight({ scenario: 'market', stat_date: statDate, period_type: 'ytd' }), [statDate])
  const cat = useApi(
    () => (meta?.categories?.length ? api.insight({ scenario: 'category', stat_date: statDate, category: category !== 'all' ? category : meta.categories[0].category_code }) : Promise.resolve(null)),
    [statDate, category, meta],
  )
  const mgr = useApi(() => api.insight({ scenario: 'manager', stat_date: statDate }), [statDate])
  const peer = useApi(() => api.insight({ scenario: 'peer', stat_date: statDate }), [statDate])
  const notes = useApi(() => api.notes(), [])
  const assumptions = useApi(() => api.assumptions(), [])

  const lists = { market, category: cat, manager: mgr, peer }

  const save = async (key: string, title: string, bullets: any[]) => {
    await api.saveNote({
      title,
      scenario: key,
      filters: { stat_date: statDate, category, manager },
      stat_period: statDate,
      summary: bullets.map((b) => b.text).join('\n'),
      metrics: { bullet_count: bullets.length },
    })
    setSaved(title)
    notes.reload()
  }

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="Research Output"
        hint={{
          title: '把看板结论固化为可复核的研究记录',
          body: '每条结论都带数据依据与统计截止日；导出文件包含口径说明页，研究记录保存当时的筛选条件与统计期，便于后续复核。',
          points: ['结论带统计截止日与筛选条件', '导出文件含口径说明页', '保存的记录保留当时的统计期与筛选条件'],
          label: '研究记录',
        }}
        meta={[{ label: '统计截止', value: dayLabel(statDate) }]}
        right={
          <>
            <span className="text-[10.5px] text-muted">导出</span>
            <a className="btn text-[11px]" href={exportUrl('/reports/export/funds', { category, manager_id: manager, fmt: 'xlsx' })}>基金明细</a>
            <a className="btn text-[11px]" href={exportUrl('/reports/export/market')}>市场专题</a>
          </>
        }
      />

      <div className="card px-5 py-4">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-1 text-[10.5px] text-muted">
          <span>统计截止 <span className="num text-ink-2">{dayLabel(statDate)}</span></span>
          <span>筛选 <span className="text-ink-2">{category === 'all' ? '全部一级分类' : meta?.categories.find((c: any) => c.category_code === category)?.category_name}</span> · <span className="text-ink-2">{manager ? meta?.managers.find((m: any) => m.manager_id === manager)?.manager_name : '全部管理人'}</span></span>
          {saved && <Badge tone="accent">已保存：{saved}</Badge>}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {SCENARIOS.map((s, i) => {
          const r = (lists as any)[s.key]
          return (
            <Card
              key={s.key}
              eyebrow={`${s.label}`}
              title={r.data?.title || '结论生成中'}
              note={`研究问题：${s.question}`}
              right={
                <button
                  className="btn text-[10.5px]"
                  disabled={!r.data?.bullets?.length}
                  onClick={() => save(s.key, r.data?.title || s.label, r.data?.bullets || [])}
                >
                  保存为研究记录
                </button>
              }
              delay={i * 50}
            >
              {r.error ? (
                <ErrorBox error={r.error} />
              ) : r.data ? (
                <>
                  <ol className="space-y-2">
                    {r.data.bullets.map((b: any, idx: number) => (
                      <li key={idx} className="flex gap-2">
                        <span className="num mt-[2px] shrink-0 text-[10px] text-muted">{String(idx + 1).padStart(2, '0')}</span>
                        <div>
                          <p className="text-[12px] leading-relaxed text-ink-2">{b.text}</p>
                          {b.basis?.length > 0 && (
                            <p className="mt-0.5 text-[9.5px] text-muted">依据：{b.basis.join(' · ')}</p>
                          )}
                        </div>
                      </li>
                    ))}
                  </ol>
                  <CaliberNote>{r.data.caliber || r.data.disclaimer}</CaliberNote>
                </>
              ) : (
                <Loading />
              )}
            </Card>
          )
        })}
      </div>

      <Card eyebrow="AI 研究摘要" title="把当前筛选条件转成结构化研究结论" note="固定输出结论、事实依据、口径与限制、下一步；每条关键数字带事实编号。">
        <AIInsight
          scene={category === 'all' ? 'market' : 'category'}
          params={{ stat_date: statDate, category: category === 'all' ? '' : category, period_type: 'ytd' }}
          label="生成 AI 研究摘要"
          autoRun
        />
      </Card>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Card
          className="xl:col-span-2"
          eyebrow="研究记录"
          title="已保存的结论"
          note="记录包含保存时的筛选条件与统计期。"
          right={<Badge tone="neutral">{notes.data?.items?.length ?? 0} 条</Badge>}
        >
          {!notes.data?.items?.length ? (
            <p className="py-8 text-center text-[12px] text-muted">尚无研究记录。点击上方「保存为研究记录」即可留存当期结论。</p>
          ) : (
            <div className="space-y-2">
              {notes.data.items.map((n: any) => (
                <div key={n.note_id} className="border border-line px-3 py-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="text-[12px] text-ink">{n.title}</div>
                      <div className="num mt-0.5 text-[9.5px] text-muted">
                        {n.scenario} · 统计期 {n.stat_period} · {n.created_at}
                      </div>
                    </div>
                    <button className="btn btn-ghost text-[10.5px] text-brick" onClick={async () => { await api.deleteNote(n.note_id); notes.reload() }}>
                      删除
                    </button>
                  </div>
                  <p className="mt-1 whitespace-pre-line border-t border-line/60 pt-1 text-[11px] leading-relaxed text-ink-2">{n.summary}</p>
                  {n.filters && Object.keys(n.filters).length > 0 && (
                    <div className="mt-1 flex flex-wrap gap-1">
                      {Object.entries(n.filters).filter(([, v]) => v && v !== 'all').map(([k, v]) => (
                        <span key={k} className="chip">{k}: {String(v)}</span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card eyebrow="导出中心" title="带口径说明的数据包" note="所有导出均带统计截止日与口径说明页，便于复核。">
          <div className="space-y-2">
            <ExportRow title="基金明细（Excel）" desc="筛选后的产品池 + 口径说明页" href={exportUrl('/reports/export/funds', { category, manager_id: manager, fmt: 'xlsx' })} />
            <ExportRow title="基金明细（CSV）" desc="便于二次分析，UTF-8 BOM" href={exportUrl('/reports/export/funds', { category, manager_id: manager, fmt: 'csv' })} />
            <ExportRow title="市场专题（Excel）" desc="核心指标/结构/趋势/排名/增长贡献 五个工作表" href={exportUrl('/reports/export/market')} />
            <ExportRow title="发行专题（Excel）" desc="月度趋势/分类结构/头部产品/管理人集中度/口径说明" href={exportUrl('/reports/export/issues', { category, manager_id: manager })} />
            <ExportRow
              title="同业对比（Excel）"
              desc={sel.length ? `已选 ${sel.length} 只产品（${sel.slice(0, 3).join('、')}${sel.length > 3 ? '…' : ''}）` : '需先在产品池/对比页勾选产品'}
              href={sel.length ? exportUrl('/reports/export/compare', { ids: selIds }) : ''}
              disabled={!sel.length}
            />
            <ExportRow
              title="净值序列（CSV）"
              desc={sel.length ? '归一化净值与基准化指数' : '需先勾选产品'}
              href={sel.length ? exportUrl('/reports/export/nav', { fund_ids: selIds }) : ''}
              disabled={!sel.length}
            />
          </div>
          <CaliberNote>导出为只读数据快照，不包含任何交易或申购赎回接口。</CaliberNote>
        </Card>
      </div>

      <Card eyebrow="口径与限制" title="引用结论前必须同时引用的说明" note="随导出文件一并下发。">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {(assumptions.data?.notes || []).map((n: any, i: number) => (
            <div key={i} className="flex gap-2">
              <span className="num shrink-0 text-[10px] text-muted">{String(i + 1).padStart(2, '0')}</span>
              <p className="text-[11px] leading-relaxed text-ink-2">{typeof n === 'string' ? n : n.text}</p>
            </div>
          ))}
        </div>
        <CaliberNote>{assumptions.data?.disclaimer}</CaliberNote>
      </Card>
    </div>
  )
}

function ExportRow({ title, desc, href, disabled }: { title: string; desc: string; href: string; disabled?: boolean }) {
  return (
    <div className={`flex items-center justify-between gap-2 border-b border-line/70 pb-1.5 last:border-0 ${disabled ? 'opacity-50' : ''}`}>
      <div>
        <div className="text-[11px] text-ink-2">{title}</div>
        <div className="text-[9.5px] text-muted">{desc}</div>
      </div>
      {disabled ? <span className="btn btn-ghost cursor-not-allowed text-[10px]">下载</span> : <a className="btn text-[10px]" href={href}>下载</a>}
    </div>
  )
}
