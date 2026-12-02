export const fmt = (v: number | null | undefined, d = 2) =>
  v === null || v === undefined || Number.isNaN(v)
    ? '—'
    : v.toLocaleString('zh-CN', { minimumFractionDigits: d, maximumFractionDigits: d })

export const fmtInt = (v: number | null | undefined) =>
  v === null || v === undefined ? '—' : Math.round(v).toLocaleString('zh-CN')

export const pct = (v: number | null | undefined, d = 2) =>
  v === null || v === undefined || Number.isNaN(v) ? '—' : `${v > 0 ? '+' : ''}${fmt(v, d)}%`

export const signed = (v: number | null | undefined, d = 2) =>
  v === null || v === undefined ? '—' : `${v > 0 ? '+' : ''}${fmt(v, d)}`

/** 规模：自动在 亿元 / 万亿元 之间切换 */
export function aum(v: number | null | undefined): { text: string; unit: string; full: string } {
  if (v === null || v === undefined) return { text: '—', unit: '', full: '—' }
  if (Math.abs(v) >= 10000) return { text: fmt(v / 10000, 2), unit: '万亿元', full: `${fmt(v, 2)} 亿元` }
  return { text: fmt(v, 2), unit: '亿元', full: `${fmt(v, 2)} 亿元` }
}

export const dateLabel = (v?: string | null) => (v ? v.replace(/-/g, '.') : '—')
export const dayLabel = (v?: string | null) => (v ? v.slice(0, 10) : '—')

export const deltaTone = (v: number | null | undefined) =>
  v === null || v === undefined || Number.isNaN(v) ? 'text-muted' : v > 0 ? 'text-accent' : v < 0 ? 'text-brick' : 'text-muted'

export const severityTone: Record<string, string> = {
  error: 'border-brick/40 bg-brick/5 text-brick',
  warn: 'border-gold/50 bg-gold/10 text-[#7A5E22]',
  info: 'border-navy/30 bg-navy/5 text-navy',
  pass: 'border-accent/30 bg-accent/5 text-accent',
}

export const CATEGORY_COLORS = [
  '#0B5B47',
  '#1E3A5F',
  '#A98A4B',
  '#B5502F',
  '#5C6B73',
  '#2E7D6E',
  '#8C6A4A',
  '#4A5D3A',
]
