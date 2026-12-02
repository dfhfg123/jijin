const FUND_KEY = 'fi.compare.funds'
const MGR_KEY = 'fi.compare.managers'

const read = (k: string): string[] => {
  try {
    return JSON.parse(localStorage.getItem(k) || '[]')
  } catch {
    return []
  }
}

const write = (k: string, v: string[]) => {
  localStorage.setItem(k, JSON.stringify(v.slice(0, 5)))
  window.dispatchEvent(new Event('compare-change'))
}

export const getFundSel = () => read(FUND_KEY)
export const getMgrSel = () => read(MGR_KEY)

export function toggleFund(id: string) {
  const cur = read(FUND_KEY)
  write(FUND_KEY, cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id])
}

export function toggleMgr(id: string) {
  const cur = read(MGR_KEY)
  write(MGR_KEY, cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id])
}

export const clearSel = (kind: 'funds' | 'managers') => write(kind === 'funds' ? FUND_KEY : MGR_KEY, [])
