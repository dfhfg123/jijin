import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { deltaTone, fmt, pct } from '../lib/format'

export function Card({
  eyebrow,
  title,
  note,
  right,
  children,
  className = '',
  delay = 0,
}: {
  eyebrow?: string
  title?: React.ReactNode
  note?: React.ReactNode
  right?: React.ReactNode
  children: React.ReactNode
  className?: string
  delay?: number
}) {
  return (
    <section
      className={`card rise ${className}`}
      style={{ animationDelay: `${delay}ms` }}
    >
      {(eyebrow || title || right) && (
        <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-3">
          <div className="min-w-0">
            {eyebrow && <div className="label-eyebrow">{eyebrow}</div>}
            {title && <h3 className="mt-0.5 truncate text-[15px] font-medium text-ink">{title}</h3>}
            {note && <p className="mt-1 text-[11px] leading-snug text-muted">{note}</p>}
          </div>
          {right && <div className="shrink-0 pt-0.5">{right}</div>}
        </header>
      )}
      <div className="px-4 py-3">{children}</div>
    </section>
  )
}

export function Delta({ value, digits = 2, suffix = '' }: { value: number | null | undefined; digits?: number; suffix?: string }) {
  if (value === null || value === undefined || Number.isNaN(value)) return <span className="num text-muted">—</span>
  return (
    <span className={`num ${deltaTone(value)}`}>
      {value > 0 ? '▲' : value < 0 ? '▼' : '·'} {pct(Math.abs(value), digits)}
      {suffix}
    </span>
  )
}

export function Badge({ tone = 'neutral', children }: { tone?: string; children: React.ReactNode }) {
  const tones: Record<string, string> = {
    neutral: 'border-line-strong bg-[#F7F4EC] text-ink-2',
    accent: 'border-accent/30 bg-accent/10 text-accent',
    brick: 'border-brick/30 bg-brick/10 text-brick',
    gold: 'border-gold/40 bg-gold/10 text-[#7A5E22]',
    navy: 'border-navy/25 bg-navy/5 text-navy',
  }
  return (
    <span className={`inline-flex items-center gap-1 border px-1.5 py-[1px] text-2xs tracking-wide ${tones[tone] || tones.neutral}`}>
      {children}
    </span>
  )
}

export function QualityBadge({ quality, isSample }: { quality?: any; isSample?: boolean }) {
  const err = quality?.error ?? 0
  const warn = quality?.warn ?? 0
  const tone = err ? 'brick' : warn ? 'gold' : 'accent'
  const text = err ? `部分缺失 ${err}` : warn ? `需关注 ${warn}` : '数据完整'
  return (
    <Link to="/datacenter" className="inline-flex items-center gap-1.5">
      {isSample && <Badge tone="navy">样例数据</Badge>}
      <Badge tone={tone}>{text}</Badge>
    </Link>
  )
}

export function Tabs({
  items,
  value,
  onChange,
}: {
  items: { key: string; label: string; count?: number }[]
  value: string
  onChange: (k: string) => void
}) {
  return (
    <div className="flex items-end gap-1 border-b border-line">
      {items.map((it) => {
        const active = it.key === value
        return (
          <button
            key={it.key}
            onClick={() => onChange(it.key)}
            className={`-mb-px border-b-2 px-3 py-2 text-[12px] transition-colors ${
              active ? 'border-accent text-accent' : 'border-transparent text-muted hover:text-ink-2'
            }`}
          >
            {it.label}
            {it.count !== undefined && <span className="num ml-1 text-2xs text-muted">{it.count}</span>}
          </button>
        )
      })}
    </div>
  )
}

export function Loading({ text = '加载中' }: { text?: string }) {
  return (
    <div className="flex items-center gap-2 py-10 text-[12px] text-muted">
      <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
      {text}…
    </div>
  )
}

export function ErrorBox({ error }: { error: string }) {
  return (
    <div className="border border-brick/30 bg-brick/5 px-4 py-3 text-[12px] text-brick">
      数据读取失败：{error}
      <p className="mt-1 text-muted">请确认后端服务已启动（backend: uvicorn app.main:app --port 8000）。</p>
    </div>
  )
}

export function Empty({ text = '当前筛选条件下暂无数据' }: { text?: string }) {
  return <div className="py-10 text-center text-[12px] text-muted">{text}</div>
}

export function Stat({
  label,
  value,
  unit,
  extra,
  tone,
}: {
  label: string
  value: React.ReactNode
  unit?: string
  extra?: React.ReactNode
  tone?: string
}) {
  return (
    <div>
      <div className="text-2xs uppercase tracking-[0.14em] text-muted">{label}</div>
      <div className="mt-1 flex items-baseline gap-1">
        <span className={`num text-[18px] leading-none ${tone || 'text-ink'}`}>{value}</span>
        {unit && <span className="text-[10px] text-muted">{unit}</span>}
      </div>
      {extra && <div className="mt-1 text-[11px] text-muted">{extra}</div>}
    </div>
  )
}

export function CaliberNote({ children }: { children: React.ReactNode }) {
  return (
    <p className="mt-2 border-l-2 border-line-strong pl-2 text-[10.5px] leading-relaxed text-muted">{children}</p>
  )
}

export function DrillLink({ to, children }: { to: string; children: React.ReactNode }) {
  return (
    <Link to={to} className="inline-flex items-center gap-1 text-[11px] text-accent hover:underline">
      {children} <span className="text-2xs">↗</span>
    </Link>
  )
}

export function Segmented({
  items,
  value,
  onChange,
  size = 'sm',
}: {
  items: { key: string; label: string }[]
  value: string
  onChange: (k: string) => void
  size?: 'sm' | 'xs'
}) {
  return (
    <div className="inline-flex border border-line bg-[#FAF8F3] p-0.5">
      {items.map((it) => (
        <button
          key={it.key}
          onClick={() => onChange(it.key)}
          className={`${size === 'xs' ? 'px-2 py-0.5 text-[10.5px]' : 'px-2.5 py-1 text-[11px]'} transition-colors ${
            value === it.key ? 'bg-surface text-ink shadow-[0_1px_2px_rgba(20,23,26,0.08)]' : 'text-muted hover:text-ink-2'
          }`}
        >
          {it.label}
        </button>
      ))}
    </div>
  )
}

export function NumCell({ v, digits = 2, unit, sign = false }: { v: number | null | undefined; digits?: number; unit?: string; sign?: boolean }) {
  if (v === null || v === undefined || Number.isNaN(v)) return <span className="num text-muted">—</span>
  const text = fmt(v, digits)
  const color = sign ? deltaTone(v) : 'text-ink'
  return (
    <span className={`num ${color}`}>
      {sign && v > 0 ? '+' : ''}
      {text}
      {unit && <span className="ml-0.5 text-[10px] text-muted">{unit}</span>}
    </span>
  )
}


/* ------------------------------------------------------------------ *
 * Select — 自定义下拉（替代原生 select，统一视觉与交互）
 * ------------------------------------------------------------------ */
export type SelectOption = { value: string; label: string; note?: string }

export function Select({
  value,
  options,
  onChange,
  placeholder = '请选择',
  width,
  mono,
  searchable,
  size = 'md',
  className = '',
  align = 'left',
}: {
  value: string
  options: SelectOption[]
  onChange: (v: string) => void
  placeholder?: string
  width?: number
  mono?: boolean
  searchable?: boolean
  size?: 'sm' | 'md'
  className?: string
  align?: 'left' | 'right'
}) {
  const [open, setOpen] = useState(false)
  const [kw, setKw] = useState('')
  const [active, setActive] = useState(0)
  const wrap = useRef<HTMLDivElement>(null)
  const panel = useRef<HTMLDivElement>(null)

  const current = options.find((o) => o.value === value)
  const withSearch = searchable ?? options.length > 12
  const filtered = kw
    ? options.filter((o) => `${o.label} ${o.value}`.toLowerCase().includes(kw.trim().toLowerCase()))
    : options

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const openPanel = () => {
    setKw('')
    setOpen(true)
    setActive(Math.max(0, options.findIndex((o) => o.value === value)))
  }

  const commit = (o?: SelectOption) => {
    if (!o) return
    onChange(o.value)
    setOpen(false)
  }

  const move = (step: number) => {
    if (!filtered.length) return
    setActive((i) => (i + step + filtered.length) % filtered.length)
  }

  const onTriggerKey = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      if (!open) openPanel()
      else move(1)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      if (!open) openPanel()
      else move(-1)
    }
  }

  const pad = size === 'sm' ? 'px-2 py-[3px] text-[10.5px]' : 'px-2 py-1 text-[11px]'

  return (
    <div ref={wrap} className={`relative inline-flex ${className}`} style={width ? { width } : undefined}>
      <button
        type="button"
        onClick={() => (open ? setOpen(false) : openPanel())}
        onKeyDown={onTriggerKey}
        aria-haspopup="listbox"
        aria-expanded={open}
        className={`flex w-full items-center justify-between gap-1.5 border border-line bg-surface text-left text-ink-2 transition-colors hover:border-line-strong focus:border-accent focus:outline-none ${pad} ${open ? 'border-accent' : ''}`}
        style={width ? { width } : undefined}
      >
        <span className={`truncate ${mono ? 'num' : ''} ${current ? '' : 'text-muted'}`}>
          {current?.label ?? placeholder}
        </span>
        <svg
          width="9"
          height="9"
          viewBox="0 0 10 10"
          className={`shrink-0 text-muted transition-transform ${open ? 'rotate-180' : ''}`}
          aria-hidden
        >
          <path d="M1.5 3.5 5 7l3.5-3.5" fill="none" stroke="currentColor" strokeWidth="1.2" />
        </svg>
      </button>

      {open && (
        <div
          ref={panel}
          role="listbox"
          className={`absolute top-full z-50 mt-1 min-w-full border border-line bg-surface shadow-[0_10px_28px_rgba(20,23,26,0.14)] ${
            align === 'right' ? 'right-0' : 'left-0'
          }`}
          style={{ width: width ? Math.max(width, 200) : undefined }}
        >
          {withSearch && (
            <div className="border-b border-line p-1.5">
              <input
                autoFocus
                value={kw}
                onChange={(e) => {
                  setKw(e.target.value)
                  setActive(0)
                }}
                onKeyDown={(e) => {
                  if (e.key === 'ArrowDown') {
                    e.preventDefault()
                    move(1)
                  } else if (e.key === 'ArrowUp') {
                    e.preventDefault()
                    move(-1)
                  } else if (e.key === 'Enter') {
                    e.preventDefault()
                    commit(filtered[active])
                  } else if (e.key === 'Escape') {
                    setOpen(false)
                  }
                }}
                placeholder="输入关键词筛选"
                className="w-full border border-line bg-[#FBF9F3] px-2 py-1 text-[11px] text-ink placeholder:text-muted focus:border-accent focus:outline-none"
              />
            </div>
          )}

          <div className="scroll-thin max-h-[268px] overflow-y-auto py-1">
            {filtered.length === 0 && <div className="px-3 py-3 text-[11px] text-muted">无匹配项</div>}
            {filtered.map((o, i) => {
              const selected = o.value === value
              return (
                <button
                  key={o.value}
                  type="button"
                  role="option"
                  aria-selected={selected}
                  onMouseEnter={() => setActive(i)}
                  onClick={() => commit(o)}
                  className={`relative flex w-full items-center justify-between gap-3 px-2.5 py-1.5 text-left text-[11.5px] ${
                    i === active ? 'bg-[#F5F1E7]' : ''
                  } ${selected ? 'text-accent' : 'text-ink-2'}`}
                >
                  {selected && <span className="absolute left-0 top-0 h-full w-[2px] bg-accent" />}
                  <span className="min-w-0">
                    <span className={`block truncate ${mono ? 'num' : ''}`}>{o.label}</span>
                    {o.note && <span className="mt-0.5 block truncate text-[10px] text-muted">{o.note}</span>}
                  </span>
                  {selected && <span className="shrink-0 text-[10px]">✓</span>}
                </button>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}

/* ------------------------------------------------------------------ *
 * InfoHint — 研究问题/口径说明，默认折叠，hover 或点击展开
 * ------------------------------------------------------------------ */
export function InfoHint({
  label = '研究问题',
  title,
  body,
  points = [],
  note,
}: {
  label?: string
  title: string
  body: string
  points?: string[]
  note?: string
}) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLSpanElement>(null)

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  return (
    <span
      ref={ref}
      className="relative inline-flex"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className={`inline-flex items-center gap-1 border-b border-dotted pb-[1px] text-[10.5px] transition-colors ${
          open ? 'border-accent text-accent' : 'border-line-strong text-muted hover:text-ink-2'
        }`}
      >
        <span
          className={`flex h-[13px] w-[13px] items-center justify-center rounded-full border text-[8.5px] leading-none ${
            open ? 'border-accent text-accent' : 'border-line-strong'
          }`}
        >
          i
        </span>
        {label}
      </button>

      {open && (
        <div className="absolute left-0 top-full z-50 mt-2 w-[380px] max-w-[86vw] border border-line bg-surface p-3.5 shadow-[0_14px_36px_rgba(20,23,26,0.16)]">
          <div className="label-eyebrow">Research Brief</div>
          <div className="mt-1 font-serif text-[14.5px] leading-snug text-ink">{title}</div>
          <p className="mt-1.5 text-[11.5px] leading-relaxed text-ink-2">{body}</p>
          {points.length > 0 && (
            <ul className="mt-2 space-y-1 border-t border-line pt-2">
              {points.map((p, i) => (
                <li key={i} className="flex gap-1.5 text-[10.5px] leading-relaxed text-muted">
                  <span className="num shrink-0 text-accent">{String(i + 1).padStart(2, '0')}</span>
                  <span>{p}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="mt-2 border-t border-line pt-1.5 text-[10px] text-muted">
            {note || '所有数字可在数据中心回溯到原始文件与计算版本。'}
          </p>
        </div>
      )}
    </span>
  )
}

/* ------------------------------------------------------------------ *
 * PageHeader — 页面级研究说明（折叠为 hover）+ 右侧操作区
 * ------------------------------------------------------------------ */
export function PageHeader({
  eyebrow,
  hint,
  meta,
  right,
  className = '',
}: {
  eyebrow: string
  hint?: { title: string; body: string; points?: string[]; note?: string; label?: string }
  meta?: { label: string; value: React.ReactNode; mono?: boolean }[]
  right?: React.ReactNode
  className?: string
}) {
  return (
    <div className={`flex flex-wrap items-center justify-between gap-x-4 gap-y-2 ${className}`}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
        <span className="label-eyebrow">{eyebrow}</span>
        {hint && <InfoHint {...hint} />}
        {meta && meta.length > 0 && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[10.5px] text-muted">
            {meta.map((m) => (
              <span key={m.label}>
                {m.label} <span className={m.mono === false ? 'text-ink-2' : 'num text-ink-2'}>{m.value}</span>
              </span>
            ))}
          </div>
        )}
      </div>
      {right && <div className="flex flex-wrap items-center gap-2">{right}</div>}
    </div>
  )
}
