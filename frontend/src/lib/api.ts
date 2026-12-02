export type Json = Record<string, any>

const qs = (params: Record<string, any> = {}) => {
  const p = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => {
    if (v === undefined || v === null || v === '' || v === 'all') return
    p.append(k, String(v))
  })
  const s = p.toString()
  return s ? `?${s}` : ''
}

async function get<T = Json>(path: string, params?: Record<string, any>): Promise<T> {
  const res = await fetch(`/api${path}${qs(params)}`)
  if (!res.ok) {
    let detail = ''
    try {
      detail = (await res.json()).detail || ''
    } catch {
      /* ignore */
    }
    throw new Error(`${res.status} ${detail || res.statusText}`)
  }
  return res.json()
}

async function post<T = Json>(path: string, params?: Record<string, any>, body?: any): Promise<T> {
  const res = await fetch(`/api${path}${qs(params)}`, {
    method: 'POST',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) {
    let detail = ''
    try {
      detail = (await res.json()).detail || ''
    } catch {
      /* ignore */
    }
    throw new Error(`${res.status} ${detail || res.statusText}`)
  }
  return res.json()
}

export const api = {
  meta: (params?: Record<string, any>) => get('/meta', params),

  overview: (params?: Record<string, any>) => get('/market/overview', params),
  trends: (params?: Record<string, any>) => get('/market/trends', params),
  structure: (params?: Record<string, any>) => get('/market/structure', params),
  managers: (params?: Record<string, any>) => get('/market/managers', params),
  dynamics: (params?: Record<string, any>) => get('/market/dynamics', params),
  contribution: (params?: Record<string, any>) => get('/market/contribution', params),
  categoryCompare: (params?: Record<string, any>) => get('/research/category-compare', params),
  categoryTrend: (params?: Record<string, any>) => get('/research/category-trend', params),
  marketFlow: (params?: Record<string, any>) => get('/research/market-flow', params),
  insight: (params?: Record<string, any>) => get('/research/insight', params),

  funds: (params?: Record<string, any>) => get('/funds', params),
  fund: (id: string, params?: Record<string, any>) => get(`/funds/${id}`, params),
  fundNav: (id: string, params?: Record<string, any>) => get(`/funds/${id}/nav`, params),
  issues: (params?: Record<string, any>) => get('/issues', params),
  searchFunds: (params?: Record<string, any>) => get('/search/funds', params),
  manager: (id: string, params?: Record<string, any>) => get(`/managers/${id}`, params),
  managerList: (params?: Record<string, any>) => get('/managers', params),
  compareFunds: (params?: Record<string, any>) => get('/compare/funds', params),
  compareManagers: (params?: Record<string, any>) => get('/compare/managers', params),

  sources: () => get('/data/sources'),
  versions: () => get('/data/versions'),
  quality: (params?: Record<string, any>) => get('/data/quality', params),
  runs: (params?: Record<string, any>) => get('/data/runs', params),
  run: (id: string) => get(`/data/runs/${id}`),
  preview: () => post('/data/update/preview'),
  update: (params?: Record<string, any>) => post('/data/update', params),
  activateVersion: (version_id: string) => post('/data/activate', { version_id }),
  removeVersion: async (id: string) => {
    const res = await fetch(`/api/data/versions/${id}`, { method: 'DELETE' })
    return res.json()
  },
  rawFiles: () => get('/data/raw-files'),
  profile: () => get('/data/profile'),
  coverage: (params?: Record<string, any>) => get('/data/coverage', params),
  reconciliation: (params?: Record<string, any>) => get('/data/reconciliation', params),
  legacy: (params?: Record<string, any>) => get('/data/legacy', params),
  latest: (params?: Record<string, any>) => get('/data/latest', params),
  livePreview: (params?: Record<string, any>) => post('/data/live/preview', params),
  liveUpdate: (params?: Record<string, any>) => post('/data/live/update', params),
  importFile: async (file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    const res = await fetch('/api/data/import', { method: 'POST', body: fd })
    return res.json()
  },

  notes: () => get('/reports/notes'),
  saveNote: (body: any) => post('/reports/notes', undefined, body),
  deleteNote: async (id: string) => {
    const res = await fetch(`/api/reports/notes/${id}`, { method: 'DELETE' })
    return res.json()
  },
  assumptions: () => get('/assumptions'),
}

export const exportUrl = (path: string, params: Record<string, any> = {}) => `/api${path}${qs(params)}`
