import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { api } from '../lib/api'
import { useDash } from '../lib/store'
import { AIResult, Bullets, factValue, scopeLabel } from './AIInsight'
import { Badge } from './ui'

type ChatResult = AIResult & {
  answer?: string
  tools_used?: { name: string; summary?: string; ok?: boolean; fact_count?: number }[]
  context?: Record<string, any>
}

type Turn = {
  role: 'user' | 'assistant'
  content: string
  result?: ChatResult
  error?: string
  streaming?: boolean
  status?: string
  tools?: string[]
}

function CitationText({ text, facts }: { text: string; facts: any[] }) {
  const byId = useMemo(() => new Map((facts || []).map((f) => [f.fact_id, f])), [facts])
  const lines = (text || '').split('\n').filter((x) => x.trim())
  return (
    <>
      {lines.map((line, li) => (
        <p key={li} className="text-[12px] leading-relaxed text-ink-2">
          {line.split(/(\[F\d+\])/g).map((part, i) => {
            const m = part.match(/^\[(F\d+)\]$/)
            if (!m) return <span key={i}>{part}</span>
            const fact = byId.get(m[1])
            if (!fact) return <span key={i}>{part}</span>
            const chip = (
              <span
                title={`${fact.label} · ${factValue(fact)} · ${scopeLabel(fact.scope)}`}
                className="num mx-[1px] inline-flex cursor-help items-center border border-accent/30 bg-accent/10 px-1 py-[1px] text-[9.5px] text-accent"
              >
                {m[1]}
              </span>
            )
            return fact.drill ? (
              <Link key={i} to={fact.drill} className="hover:underline">
                {chip}
              </Link>
            ) : (
              <span key={i}>{chip}</span>
            )
          })}
        </p>
      ))}
    </>
  )
}

function FactTable({ facts }: { facts: any[] }) {
  if (!facts?.length) return null
  return (
    <details className="mt-2 border border-line bg-paper/60">
      <summary className="cursor-pointer px-2.5 py-2 text-[10.5px] text-muted">
        引用事实 {facts.length} 项 · 点击展开核对
      </summary>
      <div className="max-h-56 overflow-auto border-t border-line">
        <table className="table-dense w-full text-[10px]">
          <thead>
            <tr>
              <th className="w-10">ID</th>
              <th>事实</th>
              <th className="text-right">数值</th>
              <th className="w-16">口径</th>
            </tr>
          </thead>
          <tbody>
            {facts.map((f) => (
              <tr key={f.fact_id}>
                <td className="num text-accent">{f.fact_id}</td>
                <td>
                  {f.drill ? (
                    <Link to={f.drill} className="hover:underline">
                      {f.label}
                    </Link>
                  ) : (
                    f.label
                  )}
                  {f.tool && <span className="ml-1 text-[9px] text-muted">· {f.tool}</span>}
                </td>
                <td className="num text-right text-ink-2">{factValue(f)}</td>
                <td className="text-[9.5px] text-muted">{scopeLabel(f.scope)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  )
}

function TurnView({ turn, index, saved, onSave }: { turn: Turn; index: number; saved: boolean; onSave: (turn: Turn) => void }) {
  if (turn.role === 'user') {
    return (
      <div className="flex justify-end">
        <div className="max-w-[88%] border border-line bg-[#F2EEE4] px-3 py-2 text-[12px] leading-relaxed text-ink">
          {turn.content}
        </div>
      </div>
    )
  }

  if (turn.error) {
    return (
      <div className="border border-brick/30 bg-brick/5 px-3 py-2 text-[11px] text-brick">
        研究助手请求失败：{turn.error}
      </div>
    )
  }

  if (turn.streaming) {
    return (
      <div className="border border-line bg-[#FBF9F3] px-3 py-2.5">
        <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
          <Badge tone="accent">AI</Badge>
          <Badge tone="gold">生成中</Badge>
          {!!turn.tools?.length && (
            <span className="text-[9.5px] text-muted">工具：{turn.tools.join(' · ')}</span>
          )}
        </div>
        {turn.status && <p className="mb-1 text-[10px] leading-relaxed text-muted">{turn.status}</p>}
        {turn.content ? (
          <p className="whitespace-pre-wrap text-[12px] leading-relaxed text-ink-2">
            {turn.content}
            <span className="ml-[2px] inline-block h-[11px] w-[2px] animate-pulse bg-accent align-middle" />
          </p>
        ) : (
          <div className="space-y-1.5">
            <div className="h-2.5 w-4/5 animate-pulse bg-line/70" />
            <div className="h-2.5 w-full animate-pulse bg-line/60" />
            <div className="h-2.5 w-2/3 animate-pulse bg-line/50" />
          </div>
        )}
      </div>
    )
  }

  const res = turn.result
  const s = res?.sections
  if (!res?.available) {
    return (
      <div className="space-y-2 border border-line bg-[#FBF9F3] px-3 py-2.5">
        <p className="text-[11px] leading-relaxed text-muted">{res?.reason || 'AI 研究助手暂不可用。'}</p>
        <Bullets items={res?.fallback?.bullets || []} />
      </div>
    )
  }

  const facts = res.facts || []
  const cited = new Set((res.validation?.cited_fact_ids || []) as string[])
  const usedFacts = facts.filter((f) => cited.has(f.fact_id))

  return (
    <div className="border border-line bg-[#FBF9F3] px-3 py-2.5">
      <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
        <Badge tone="accent">AI</Badge>
        {res.validation?.valid ? <Badge tone="accent">引用校验通过</Badge> : <Badge tone="gold">需复核</Badge>}
        {res.tools_used?.length ? (
          <span className="text-[9.5px] text-muted">
            工具：{res.tools_used.map((t) => `${t.name}${t.ok === false ? '（失败）' : ''}`).join(' · ')}
          </span>
        ) : null}
      </div>

      <CitationText text={s?.conclusion || res.answer || ''} facts={facts} />

      {!!s?.evidence?.length && (
        <div className="mt-2 border-t border-line/70 pt-2">
          <div className="label-eyebrow mb-1">事实依据</div>
          <Bullets items={s.evidence} />
        </div>
      )}

      {!!s?.caveats?.length && (
        <div className="mt-2 border-t border-line/70 pt-2">
          <div className="label-eyebrow mb-1">口径与限制</div>
          <ul className="space-y-1">
            {s.caveats.map((x, i) => (
              <li key={i} className="text-[10.5px] leading-relaxed text-muted">
                · {x}
              </li>
            ))}
          </ul>
        </div>
      )}

      {!!s?.next_steps?.length && (
        <div className="mt-2 border-t border-line/70 pt-2">
          <div className="label-eyebrow mb-1">下一步查看</div>
          <ul className="space-y-1">
            {s.next_steps.map((x, i) => (
              <li key={i} className="text-[10.5px] leading-relaxed text-ink-2">
                {i + 1}. {x}
              </li>
            ))}
          </ul>
        </div>
      )}

      {!!res.suggested?.length && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {res.suggested.slice(0, 4).map((x, i) => (
            <Link key={i} to={x.path} className="border border-line bg-paper px-2 py-1 text-[10px] text-ink-2 hover:border-accent/40 hover:text-accent">
              {x.label} →
            </Link>
          ))}
        </div>
      )}

      <FactTable facts={usedFacts.length ? usedFacts : facts} />

      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-line/70 pt-2">
        <span className="text-[9.5px] text-muted">
          {res.model} · {(res.latency_ms || 0) / 1000}s
          {res.usage?.total_tokens ? ` · ${res.usage.total_tokens} tokens` : ''}
          {res.validation?.note ? ` · ${res.validation.note}` : ''}
        </span>
        <button className="btn btn-ghost text-[10px]" onClick={() => onSave(turn)} disabled={saved}>
          {saved ? '已保存' : '保存为研究记录'}
        </button>
      </div>
    </div>
  )
}

export function ResearchAssistant() {
  const [open, setOpen] = useState(false)
  const [turns, setTurns] = useState<Turn[]>([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [saved, setSaved] = useState<Set<number>>(new Set())
  const scroller = useRef<HTMLDivElement>(null)
  const { statDate, category, manager } = useDash()
  const loc = useLocation()
  const [sp] = useSearchParams()

  const context = useMemo(() => {
    const c: Record<string, any> = { stat_date: statDate }
    if (category && category !== 'all') c.category = category
    if (manager) c.manager_id = manager
    const fundId = loc.pathname.match(/^\/funds\/([^/]+)/)?.[1]
    if (fundId) c.fund_id = decodeURIComponent(fundId)
    const managerId = loc.pathname.match(/^\/managers\/([^/]+)/)?.[1]
    if (managerId) c.manager_id = decodeURIComponent(managerId)
    const ids = (sp.get('ids') || '').split(',').filter(Boolean)
    if (ids.length) c.fund_ids = ids.slice(0, 5)
    const mids = (sp.get('mids') || '').split(',').filter(Boolean)
    if (!c.manager_id && mids.length === 1) c.manager_id = mids[0]
    return c
  }, [statDate, category, manager, loc.pathname, sp])

  const suggestions = useMemo(() => {
    if (context.fund_id) {
      return [
        '这只产品的规模、费率和近一年风险收益如何？',
        '这只产品在同类中的排名和分位如何？',
        '这只产品有哪些口径与数据限制需要注意？',
      ]
    }
    if (context.fund_ids?.length) return ['对比这些产品的收益、波动和费率差异', '这些产品是否可直接排名比较？口径限制是什么？']
    if (context.manager_id) return ['这家管理人的规模、排名和产品结构如何？', '这家管理人的费率与近一年样本收益如何？']
    if (context.category) return ['这个分类本期规模变化和增长贡献如何？', '这个分类的估算净申购和样本产品结构如何？']
    return [
      '本期全市场规模和结构有哪些变化？',
      '哪些类型对规模增长贡献最大？',
      '头部管理人格局如何？',
      '当前数据有哪些口径与质量限制？',
    ]
  }, [context])

  useEffect(() => {
    if (!open) return
    const t = setTimeout(() => scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: 'smooth' }), 30)
    return () => clearTimeout(t)
  }, [turns, loading, open])

  const send = async (text?: string) => {
    const question = (text ?? input).trim()
    if (!question || loading) return
    const history = [
      ...turns.filter((t) => !t.error && t.content).map((t) => ({ role: t.role, content: t.content })),
      { role: 'user', content: question },
    ].slice(-8)
    const assistantIndex = turns.length + 1
    setTurns((prev) => [
      ...prev,
      { role: 'user', content: question },
      { role: 'assistant', content: '', streaming: true, status: '正在连接研究助手…', tools: [] },
    ])
    setInput('')
    setLoading(true)
    let streamed = ''
    let doneReceived = false
    const patch = (next: Partial<Turn>) =>
      setTurns((prev) => prev.map((t, i) => (i === assistantIndex ? { ...t, ...next } : t)))
    try {
      await api.aiChatStream(
        { messages: history, context },
        {
          onStatus: (text) => patch({ status: text }),
          onTool: (tool) => {
            setTurns((prev) =>
              prev.map((t, i) => {
                if (i !== assistantIndex) return t
                const names = [...(t.tools || [])]
                if (tool?.name && !names.includes(tool.name)) names.push(tool.name)
                return {
                  ...t,
                  tools: names,
                  status: tool?.name
                    ? `已调用 ${tool.name}${tool.summary ? `：${tool.summary}` : ''}`
                    : t.status,
                }
              }),
            )
          },
          onDelta: (chunk) => {
            streamed += chunk
            patch({ content: streamed, status: '' })
          },
          onDone: (data: ChatResult) => {
            doneReceived = true
            const answer = data.answer || data.sections?.conclusion || ''
            patch({ content: answer, result: data, streaming: false, status: '' })
          },
          onError: (message) => patch({ error: message, streaming: false, status: '' }),
        },
      )
      if (!doneReceived) patch({ error: '流式响应提前结束，请重试', streaming: false, status: '' })
    } catch (e: any) {
      patch({ error: e?.message || '请求失败', streaming: false, status: '' })
    } finally {
      setLoading(false)
    }
  }

  const save = async (turn: Turn) => {
    const res = turn.result
    if (!res?.available || !res.sections) return
    const idx = turns.indexOf(turn)
    try {
      await api.saveNote({
        title: `研究问答：${(res.sections.conclusion || res.answer || '').slice(0, 36)}`,
        scenario: 'chat',
        filters: { ...context, ai: true },
        data_version: res.version_id,
        stat_period: res.stat_date,
        summary: [res.sections.conclusion || res.answer, ...(res.sections.evidence || []), ...(res.sections.caveats || []), ...(res.sections.next_steps || [])]
          .filter(Boolean)
          .join('\n'),
        metrics: {
          ai_generation_id: res.generation_id,
          cited_fact_ids: res.validation?.cited_fact_ids || [],
          model: res.model,
          prompt_version: res.prompt_version,
          tools_used: res.tools_used?.map((t) => t.name) || [],
        },
      })
      setSaved((prev) => new Set(prev).add(idx))
    } catch (e: any) {
      alert(e?.message || '保存失败')
    }
  }

  return (
    <>
      {!open && (
        <button
          onClick={() => setOpen(true)}
          className="fixed bottom-5 right-5 z-40 flex items-center gap-2 border border-accent/40 bg-[#FBF9F3] px-3.5 py-2.5 text-[12px] text-ink shadow-lg transition hover:border-accent hover:text-accent"
        >
          <span className="flex h-5 w-5 items-center justify-center rounded-full bg-accent text-[9px] font-semibold text-white">AI</span>
          研究助手
        </button>
      )}

      {open && (
        <section className="fixed bottom-4 right-4 z-50 flex h-[min(740px,calc(100vh-32px))] w-[min(470px,calc(100vw-24px))] flex-col border border-line-strong bg-paper shadow-2xl">
          <header className="flex items-start justify-between gap-2 border-b border-line px-3.5 py-3">
            <div>
              <div className="flex items-center gap-2">
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-accent text-[9px] font-semibold text-white">AI</span>
                <h3 className="font-serif text-[14px] text-ink">研究助手</h3>
                <Badge tone="navy">事实可回溯</Badge>
              </div>
              <p className="mt-1 text-[9.5px] leading-relaxed text-muted">
                先调用白名单工具，再基于已落库指标回答；数字带引用，失败自动降级。
              </p>
            </div>
            <button className="text-[16px] leading-none text-muted hover:text-ink" onClick={() => setOpen(false)} title="关闭">
              ×
            </button>
          </header>

          <div ref={scroller} className="flex-1 space-y-3 overflow-y-auto px-3.5 py-3">
            {!turns.length && (
              <div className="space-y-2.5">
                <div className="border border-line bg-[#FBF9F3] px-3 py-2.5 text-[11px] leading-relaxed text-ink-2">
                  可以问市场结构、分类贡献、管理人、产品、对比和数据质量问题。助手会先检索事实，再给出带 [F#] 引用的回答。
                </div>
                <div className="label-eyebrow">可以这样问</div>
                <div className="flex flex-col gap-1.5">
                  {suggestions.map((q) => (
                    <button
                      key={q}
                      onClick={() => send(q)}
                      className="border border-line bg-paper px-2.5 py-2 text-left text-[11px] leading-relaxed text-ink-2 hover:border-accent/40 hover:text-accent"
                    >
                      {q} →
                    </button>
                  ))}
                </div>
              </div>
            )}

            {turns.map((t, i) => (
              <TurnView key={i} turn={t} index={i} saved={saved.has(i)} onSave={save} />
            ))}

            {loading && !turns[turns.length - 1]?.streaming && (
              <div className="flex items-center gap-2 border border-line bg-[#FBF9F3] px-3 py-2.5 text-[11px] text-muted">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
                正在检索事实并生成回答，通常需要十几秒…
              </div>
            )}
          </div>

          <div className="border-t border-line px-3 py-2.5">
            <div className="mb-1.5 flex flex-wrap items-center gap-1 text-[9px] text-muted">
              {context.fund_id && <span className="border border-line px-1.5 py-[1px]">产品上下文</span>}
              {context.manager_id && <span className="border border-line px-1.5 py-[1px]">管理人上下文</span>}
              {context.category && <span className="border border-line px-1.5 py-[1px]">分类 {context.category}</span>}
              <span className="border border-line px-1.5 py-[1px]">统计期 {statDate || '—'}</span>
            </div>
            <div className="flex items-end gap-1.5">
              <textarea
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    send()
                  }
                }}
                rows={2}
                maxLength={2000}
                placeholder="问一个可核查的数据问题…（Enter 发送，Shift+Enter 换行）"
                className="min-h-[38px] flex-1 resize-none border border-line bg-[#FBF9F3] px-2.5 py-2 text-[11.5px] leading-relaxed text-ink outline-none focus:border-accent/50"
              />
              <button className="btn h-[38px] px-3 text-[11px]" onClick={() => send()} disabled={loading || !input.trim()}>
                发送
              </button>
            </div>
            <p className="mt-1.5 text-[9px] leading-relaxed text-muted">
              AI 生成内容基于系统已计算指标，不构成投资建议；样本口径结论不代表全市场。
            </p>
          </div>
        </section>
      )}
    </>
  )
}
