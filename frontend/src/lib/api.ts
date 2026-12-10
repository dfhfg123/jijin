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


export type ChatStreamHandlers = {
  onStatus?: (text: string) => void
  onTool?: (tool: any) => void
  onDelta?: (text: string) => void
  onDone?: (result: any) => void
  onError?: (message: string) => void
}

function dispatchSSE(block: string, handlers: ChatStreamHandlers) {
  let event = 'message'
  const dataLines: string[] = []
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim())
  }
  if (!dataLines.length) return
  let data: any = dataLines.join('\n')
  try {
    data = JSON.parse(data)
  } catch {
    /* keep raw */
  }
  if (event === 'status') handlers.onStatus?.(String(data?.text || ''))
  else if (event === 'tool') handlers.onTool?.(data)
  else if (event === 'delta') handlers.onDelta?.(String(data?.text || ''))
  else if (event === 'done') handlers.onDone?.(data)
  else if (event === 'error') handlers.onError?.(String(data?.message || '流式请求失败'))
}

async function chatStream(body: any, handlers: ChatStreamHandlers, signal?: AbortSignal): Promise<void> {
  const res = await fetch('/api/ai/chat/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(body),
    signal,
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
  if (!res.body) throw new Error('浏览器不支持流式响应')
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')
    let idx = buffer.indexOf('\n\n')
    while (idx >= 0) {
      const block = buffer.slice(0, idx).trim()
      buffer = buffer.slice(idx + 2)
      if (block) dispatchSSE(block, handlers)
      idx = buffer.indexOf('\n\n')
    }
  }
  buffer += decoder.decode()
  if (buffer.trim()) dispatchSSE(buffer.trim(), handlers)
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

  aiStatus: () => get('/ai/status'),
  aiInterpret: (body: any) => post('/ai/interpret', undefined, body),
  aiChat: (body: any) => post('/ai/chat', undefined, body),
  aiChatStream: chatStream,

  funds: (params?: Record<string, any>) => get('/funds', params),
  fund: (id: string, params?: Record<string, any>) => get(`/funds/${id}`, params),
  fundNav: (id: string, params?: Record<string, any>) => get(`/funds/${id}/nav`, params),
  issues: (params?: Record<string, any>) => get('/issues', params),
  issueAnalysis: (params?: Record<string, any>) => get('/issues/analysis', params),
  searchFunds: (params?: Record<string, any>) => get('/search/funds', params),
  manager: (id: string, params?: Record<string, any>) => get(`/managers/${id}`, params),
  managerList: (params?: Record<string, any>) => get('/managers', params),
  compareFunds: (params?: Record<string, any>) => get('/compare/funds', params),
  compareManagers: (params?: Record<string, any>) => get('/compare/managers', params),

  sources: () => get('/data/sources'),
  quality: (params?: Record<string, any>) => get('/data/quality', params),
  runs: (params?: Record<string, any>) => get('/data/runs', params),
  run: (id: string) => get(`/data/runs/${id}`),
  rawFiles: () => get('/data/raw-files'),
  profile: () => get('/data/profile'),
  coverage: (params?: Record<string, any>) => get('/data/coverage', params),
  freshness: () => get('/data/freshness'),
  reconciliation: (params?: Record<string, any>) => get('/data/reconciliation', params),
  legacy: (params?: Record<string, any>) => get('/data/legacy', params),
  latest: (params?: Record<string, any>) => get('/data/latest', params),
  demoStatus: () => get('/data/demo/status'),
  demoApply: () => post('/data/demo/apply'),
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
