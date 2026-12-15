import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { fmt } from '../lib/format'
import { Badge, CaliberNote } from './ui'

export type AIResult = {
  available: boolean
  reason?: string
  scene?: string
  title?: string
  stat_date?: string
  scope?: string
  version_id?: string
  model?: string
  prompt_version?: string
  generation_id?: string
  sections?: { conclusion?: string; evidence?: string[]; caveats?: string[]; next_steps?: string[] }
  citations?: any[]
  facts?: any[]
  suggested?: { label: string; path: string }[]
  validation?: { valid?: boolean; cited_fact_ids?: string[]; invalid_citations?: string[]; cited_without_number?: string[]; missing_sample_label?: boolean; no_citations?: boolean; note?: string }
  usage?: { prompt_tokens?: number; completion_tokens?: number; total_tokens?: number }
  latency_ms?: number
  cached?: boolean
  fallback?: { bullets?: any[]; caliber?: string; disclaimer?: string }
  disclaimer?: string
}

export function factValue(f: any) {
  const v = f?.value
  if (typeof v === 'number') {
    const digits = Number.isInteger(v) ? 0 : 2
    return `${fmt(v, digits)}${f.unit ? ` ${f.unit}` : ''}`
  }
  return `${v ?? '—'}${f.unit ? ` ${f.unit}` : ''}`
}

export function scopeLabel(scope?: string) {
  if (scope === 'sample') return '样本口径'
  if (scope === 'market') return '市场口径'
  if (scope?.includes('sample')) return '市场+样本'
  return scope || '口径'
}

export function Bullets({ items }: { items: any[] }) {
  if (!items?.length) return null
  return (
    <ol className="space-y-1.5">
      {items.map((b, i) => {
        const text = typeof b === 'string' ? b : b?.text
        const basis = typeof b === 'object' ? b?.basis : null
        return (
          <li key={i} className="flex gap-2">
            <span className="num mt-[2px] shrink-0 text-[10px] text-muted">{String(i + 1).padStart(2, '0')}</span>
            <div>
              <p className="text-[12px] leading-relaxed text-ink-2">{text}</p>
              {basis?.length > 0 && <p className="mt-0.5 text-[9.5px] text-muted">依据：{basis.join(' · ')}</p>}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

export function AIInsight({
  scene,
  params = {},
  label = 'AI 解读',
  disabled = false,
  disabledHint = '',
  savable = true,
  autoRun = false,
}: {
  scene: string
  params?: Record<string, any>
  label?: string
  disabled?: boolean
  disabledHint?: string
  savable?: boolean
  autoRun?: boolean
}) {
  const [loading, setLoading] = useState(false)
  const [res, setRes] = useState<AIResult | null>(null)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const [saveError, setSaveError] = useState('')
  const paramKey = JSON.stringify(params)
  const activeKey = `${scene}|${paramKey}`
  const activeKeyRef = useRef(activeKey)
  const autoKeyRef = useRef('')

  useEffect(() => {
    activeKeyRef.current = activeKey
    setRes(null)
    setError('')
    setSaved(false)
    setSaveError('')
  }, [scene, paramKey, activeKey])

  const run = async () => {
    if (disabled) return
    const key = activeKeyRef.current
    setLoading(true)
    setError('')
    setSaveError('')
    setSaved(false)
    try {
      const data = await api.aiInterpret({ scene, ...params })
      if (activeKeyRef.current !== key) return
      setRes(data as AIResult)
    } catch (e: any) {
      if (activeKeyRef.current !== key) return
      setError(e?.message || 'AI 请求失败')
    } finally {
      if (activeKeyRef.current === key) setLoading(false)
    }
  }

  useEffect(() => {
    if (!autoRun || disabled) return
    const key = `${scene}|${paramKey}`
    if (autoKeyRef.current === key) return
    autoKeyRef.current = key
    void run()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoRun, disabled, scene, paramKey])

  const save = async () => {
    if (!res?.available || !res.sections) return
    try {
      const s = res.sections
      await api.saveNote({
        title: res.title || label,
        scenario: res.scene || scene,
        filters: {
          stat_date: params.stat_date || res.stat_date,
          category: params.category,
          manager_id: params.manager_id,
          fund_id: params.fund_id,
          fund_ids: params.fund_ids,
          ai: true,
        },
        data_version: res.version_id,
        stat_period: res.stat_date,
        summary: [s.conclusion, ...(s.evidence || []), ...(s.caveats || []), ...(s.next_steps || [])]
          .filter(Boolean)
          .join('\n'),
        metrics: {
          ai_generation_id: res.generation_id,
          cited_fact_ids: res.validation?.cited_fact_ids || [],
          model: res.model,
          prompt_version: res.prompt_version,
        },
      })
      setSaved(true)
    } catch (e: any) {
      setSaveError(e?.message || '保存失败')
    }
  }

  return (
    <div className="border border-line bg-[#FBF9F3] px-3.5 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="accent">AI</Badge>
          <span className="text-[10.5px] text-muted">
            基于当前数据版本与已落库指标 · 数字可回溯
            {autoRun && <span className="ml-1.5 text-muted/80">· 进入页面自动生成</span>}
          </span>
        </div>
        {(!autoRun || !!res || !!error) && (
          <button className="btn text-[10.5px]" onClick={run} disabled={loading || disabled}>
            {loading ? '生成中…' : res?.available ? '重新生成' : error ? '重试' : label}
          </button>
        )}
      </div>

      {disabled && <p className="mt-2 text-[10.5px] text-muted">{disabledHint || '当前条件不足以生成 AI 解读。'}</p>}

      {loading && (
        <div className="mt-3 flex items-center gap-2 text-[11px] text-muted">
          <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
          AI 正在组织事实并生成研究解读，通常需要数秒…
        </div>
      )}

      {error && (
        <div className="mt-3 border border-brick/30 bg-brick/5 px-3 py-2 text-[11px] text-brick">
          AI 请求失败：{error}
          <button className="ml-2 underline" onClick={run}>重试</button>
        </div>
      )}

      {res && !res.available && (
        <div className="mt-3 space-y-2">
          <p className="text-[11px] leading-relaxed text-muted">
            {res.reason || 'AI 暂不可用，以下回退为系统确定性结论。'}
          </p>
          <Bullets items={res.fallback?.bullets || []} />
          <CaliberNote>{res.fallback?.caliber || res.fallback?.disclaimer}</CaliberNote>
        </div>
      )}

      {res?.available && res.sections && (
        <div className="mt-3 space-y-3">
          <div>
            <div className="label-eyebrow">结论</div>
            <p className="mt-1 text-[12.5px] leading-relaxed text-ink-2">{res.sections.conclusion}</p>
          </div>

          {!!res.sections.evidence?.length && (
            <div>
              <div className="label-eyebrow">事实依据</div>
              <div className="mt-1"><Bullets items={res.sections.evidence} /></div>
            </div>
          )}

          {!!res.sections.caveats?.length && (
            <div>
              <div className="label-eyebrow">口径与限制</div>
              <ul className="mt-1 space-y-1">
                {res.sections.caveats.map((c, i) => (
                  <li key={i} className="flex gap-2 text-[11px] leading-relaxed text-muted">
                    <span className="num shrink-0 text-[9.5px]">!</span>
                    <span>{c}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {!!res.sections.next_steps?.length && (
            <div>
              <div className="label-eyebrow">下一步查看</div>
              <ul className="mt-1 space-y-1">
                {res.sections.next_steps.map((s, i) => (
                  <li key={i} className="flex gap-2 text-[11px] leading-relaxed text-ink-2">
                    <span className="num shrink-0 text-accent">→</span>
                    <span>{s}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {!!res.citations?.length && (
            <div>
              <div className="label-eyebrow">引用事实</div>
              <div className="mt-1 flex flex-wrap gap-1.5">
                {res.citations.map((f) => (
                  <span
                    key={f.fact_id}
                    className="inline-flex max-w-full items-center gap-1 border border-line bg-surface px-1.5 py-0.5 text-[10px]"
                    title={[f.caliber, f.source].filter(Boolean).join(' · ')}
                  >
                    <span className="num text-accent">{f.fact_id}</span>
                    <span className="truncate text-ink-2">{f.label}</span>
                    <span className="num shrink-0 text-muted">{factValue(f)}</span>
                    {f.drill && (
                      <Link to={f.drill} className="shrink-0 text-accent hover:underline">↗</Link>
                    )}
                  </span>
                ))}
              </div>
            </div>
          )}

          {!!res.suggested?.length && (
            <div className="flex flex-wrap gap-1.5">
              {res.suggested.map((s) => (
                <Link key={s.path} to={s.path} className="btn text-[10px]">{s.label} ↗</Link>
              ))}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2 border-t border-line pt-2 text-[9.5px] text-muted">
            <Badge tone={res.validation?.valid === false ? 'gold' : 'accent'}>
              {res.validation?.note || '引用校验'}
            </Badge>
            {res.cached && <span className="chip">缓存</span>}
            <span className="num">{res.stat_date || '—'}</span>
            <span>{res.model}</span>
            {res.usage?.total_tokens !== undefined && <span className="num">{res.usage.total_tokens} tokens</span>}
            {res.latency_ms !== undefined && <span className="num">{res.latency_ms} ms</span>}
            {savable && (
              <button className="btn btn-ghost ml-auto text-[10px]" onClick={save} disabled={saved}>
                {saved ? '已保存为研究记录' : '保存为研究记录'}
              </button>
            )}
          </div>

          {!!res.facts?.length && (
            <details className="border-t border-line pt-2">
              <summary className="cursor-pointer text-[10.5px] text-muted hover:text-ink-2">
                查看本次使用的 {res.facts.length} 项事实
              </summary>
              <div className="scroll-thin mt-2 max-h-[260px] overflow-y-auto border border-line bg-surface">
                <table className="w-full table-dense">
                  <thead>
                    <tr>
                      <th>事实</th>
                      <th className="text-right">数值</th>
                      <th>范围</th>
                    </tr>
                  </thead>
                  <tbody>
                    {res.facts.map((f) => (
                      <tr key={f.fact_id}>
                        <td className="max-w-[360px]">
                          <span className="num mr-1 text-[9.5px] text-accent">{f.fact_id}</span>
                          <span className="truncate text-[10.5px]">{f.label}</span>
                        </td>
                        <td className="num whitespace-nowrap text-right text-[10.5px]">{factValue(f)}</td>
                        <td className="text-[9.5px] text-muted">{scopeLabel(f.scope)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}

          <CaliberNote>{res.disclaimer}</CaliberNote>
          {saveError && <p className="text-[10px] text-brick">{saveError}</p>}
        </div>
      )}
    </div>
  )
}
