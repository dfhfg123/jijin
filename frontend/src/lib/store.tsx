import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from './api'

type Meta = {
  stat_dates: string[]
  latest_stat_date: string
  categories: any[]
  managers: any[]
  version: any
  data_updated_at: string
  sample: any
  disclaimer: string
}

type Ctx = {
  meta: Meta | null
  loading: boolean
  error: string | null
  statDate: string
  setStatDate: (v: string) => void
  category: string
  setCategory: (v: string) => void
  manager: string
  setManager: (v: string) => void
  months: number
  setMonths: (v: number) => void
  resetFilters: () => void
  catName: (code: string) => string
}

const DashCtx = createContext<Ctx | null>(null)

export function DashProvider({ children }: { children: React.ReactNode }) {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [sp, setSp] = useSearchParams()

  useEffect(() => {
    api
      .meta()
      .then((d) => setMeta(d as Meta))
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false))
  }, [])

  const statDate = sp.get('stat_date') || meta?.latest_stat_date || ''
  const category = sp.get('category') || 'all'
  const manager = sp.get('manager') || ''
  const months = Number(sp.get('months') || 24)

  const patch = (kv: Record<string, string | number | null>) => {
    const next = new URLSearchParams(sp)
    Object.entries(kv).forEach(([k, v]) => {
      if (v === null || v === '' || v === 'all' || (k === 'months' && Number(v) === 24)) next.delete(k)
      else next.set(k, String(v))
    })
    setSp(next, { replace: true })
  }

  const value = useMemo<Ctx>(
    () => ({
      meta,
      loading,
      error,
      statDate,
      setStatDate: (v) => patch({ stat_date: v }),
      category,
      setCategory: (v) => patch({ category: v }),
      manager,
      setManager: (v) => patch({ manager: v }),
      months,
      setMonths: (v) => patch({ months: v }),
      resetFilters: () => patch({ stat_date: null, category: null, manager: null, months: null }),
      catName: (code: string) => meta?.categories.find((c: any) => c.category_code === code)?.category_name || code,
    }),
    [meta, loading, error, statDate, category, manager, months, sp],
  )

  return <DashCtx.Provider value={value}>{children}</DashCtx.Provider>
}

export function useDash() {
  const ctx = useContext(DashCtx)
  if (!ctx) throw new Error('useDash must be used within DashProvider')
  return ctx
}
