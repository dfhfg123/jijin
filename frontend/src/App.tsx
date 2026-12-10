import { Navigate, NavLink, Route, Routes, useLocation, useParams } from 'react-router-dom'
import { DashProvider, useDash } from './lib/store'
import { dayLabel } from './lib/format'
import { Badge, QualityBadge, Segmented, Select } from './components/ui'
import Overview from './pages/Overview'
import Research from './pages/Research'
import Funds from './pages/Funds'
import FundDetail from './pages/FundDetail'
import Issues from './pages/Issues'
import Peers from './pages/Peers'
import ManagerDetail from './pages/ManagerDetail'
import DataCenter from './pages/DataCenter'
import Reports from './pages/Reports'
import { ResearchAssistant } from './components/ResearchAssistant'

const NAV = [
  { to: '/', label: '市场总览', en: 'Market Overview', desc: '规模·结构·格局' },
  { to: '/research', label: '市场专题', en: 'Research', desc: '类型·增长·管理人' },
  { to: '/funds', label: '产品研究', en: 'Fund Research', desc: '产品库·详情' },
  { to: '/issues', label: '新发基金', en: 'New Issues', desc: '发行·成立' },
  { to: '/peers', label: '同业对比', en: 'Peer Comparison', desc: '产品·管理人' },
  { to: '/datacenter', label: '数据中心', en: 'Data Center', desc: '来源·质量·更新' },
  { to: '/reports', label: '研究报告', en: 'Reports', desc: '导出·结论留存' },
]

function Sidebar() {
  const { meta } = useDash()
  return (
    <aside className="fixed left-0 top-0 z-30 flex h-full w-[218px] flex-col border-r border-line bg-[#FAF8F3]/80 backdrop-blur">
      <div className="border-b border-line px-5 py-5">
        <div className="label-eyebrow">Public Fund Intelligence</div>
        <h1 className="mt-1.5 font-serif text-[17px] leading-tight text-ink">
          公募基金
          <br />
          市场研究驾驶舱
        </h1>
        <div className="mt-3 flex flex-wrap items-center gap-1">
          {meta?.version?.is_sample
            ? <Badge tone="navy">样例数据</Badge>
            : <Badge tone="accent">真实数据</Badge>}
        </div>
      </div>

      <nav className="flex-1 overflow-y-auto py-2">
        {NAV.map((n) => (
          <NavLink
            key={n.to}
            to={n.to}
            end={n.to === '/'}
            className={({ isActive }) =>
              `group relative flex items-start gap-2.5 px-5 py-2.5 transition-colors ${
                isActive ? 'bg-surface text-ink' : 'text-ink-2 hover:bg-[#F2EEE4]'
              }`
            }
          >
            {({ isActive }) => (
              <>
                <span
                  className={`absolute left-0 top-0 h-full w-[2px] ${isActive ? 'bg-accent' : 'bg-transparent'}`}
                />
                <span className="min-w-0">
                  <span className="block text-[13px] leading-tight">{n.label}</span>
                  <span className="block text-[10px] tracking-wide text-muted">{n.desc}</span>
                </span>
              </>
            )}
          </NavLink>
        ))}
      </nav>

      <div className="border-t border-line px-5 py-4 text-[10px] leading-relaxed text-muted">
        <div className="flex items-center justify-between">
          <span className="label-eyebrow">Stat Period</span>
          <span className="num text-ink-2">{dayLabel(meta?.latest_stat_date)}</span>
        </div>
        <div className="mt-1.5 flex items-center justify-between">
          <span className="label-eyebrow">Updated</span>
          <span className="num text-ink-2">{meta?.data_updated_at?.slice(5, 16) ?? '—'}</span>
        </div>
        {/* <p className="mt-3 border-t border-line pt-2">研究与分析工具，不构成投资建议，不提供交易能力。</p> */}
      </div>
    </aside>
  )
}

function TopBar() {
  const { meta, statDate, setStatDate, category, setCategory, manager, setManager, months, setMonths, resetFilters, loading } =
    useDash()
  const loc = useLocation()
  const titles: Record<string, string> = {
    '/': '市场总览',
    '/research': '市场专题分析',
    '/funds': '产品研究 · 基金产品库',
    '/issues': '产品动态 · 新发与成立',
    '/peers': '同业对比',
    '/datacenter': '数据中心',
    '/reports': '研究报告',
  }
  const title = loc.pathname.startsWith('/funds/')
    ? '产品研究 · 基金详情'
    : loc.pathname.startsWith('/managers/')
      ? '市场专题 · 管理人分析'
      : titles[loc.pathname] || '公募基金市场研究驾驶舱'

  return (
    <header className="sticky top-0 z-20 border-b border-line bg-paper/90 backdrop-blur">
      <div className="flex items-center justify-between gap-4 px-6 py-2.5">
        <div className="flex items-baseline gap-3">
          <h2 className="font-serif text-[16px] text-ink">{title}</h2>
          {loading && <span className="text-2xs text-muted">同步中…</span>}
        </div>
        <div className="flex items-center gap-2 text-[11px] text-muted">
          <span className="label-eyebrow">统计截止</span>
          <span className="num text-ink-2">{dayLabel(statDate)}</span>
          <QualityBadge quality={meta?.version?.quality || {}} isSample={meta?.version?.is_sample} />
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line/70 px-6 py-2">
        <FilterItem label="统计期">
          <Select
            value={statDate}
            onChange={setStatDate}
            width={128}
            mono
            options={(meta?.stat_dates || []).slice().reverse().map((d: string) => ({ value: d, label: d }))}
          />
        </FilterItem>
        <FilterItem label="基金类型">
          <Select
            value={category}
            onChange={setCategory}
            width={140}
            options={[
              { value: 'all', label: '全部一级分类' },
              ...(meta?.categories || []).map((c: any) => ({ value: c.category_code, label: c.category_name })),
            ]}
          />
        </FilterItem>
        <FilterItem label="管理人">
          <Select
            value={manager}
            onChange={setManager}
            width={196}
            searchable
            options={[
              { value: '', label: '全部管理人' },
              ...(meta?.managers || []).map((m: any) => ({ value: m.manager_id, label: m.manager_name })),
            ]}
          />
        </FilterItem>
        <FilterItem label="区间">
          <Segmented
            items={[
              { key: '6', label: '6M' },
              { key: '12', label: '12M' },
              { key: '24', label: '24M' },
              { key: '45', label: '全量' },
            ]}
            value={String(months)}
            onChange={(k) => setMonths(Number(k))}
          />
        </FilterItem>
        <button className="btn btn-ghost ml-auto text-[10.5px]" onClick={resetFilters}>
          重置筛选
        </button>
        <div className="flex items-center gap-2 text-10px">
          <span className="text-[10px] text-muted">样本覆盖</span>
          <span className="num text-[11px] text-ink-2">{meta?.sample?.coverage_pct ?? '—'}%</span>
        </div>
      </div>
    </header>
  )
}

function FilterItem({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex items-center gap-1.5">
      <span className="text-[10px] uppercase tracking-[0.12em] text-muted">{label}</span>
      {children}
    </label>
  )
}

/** 兼容旧链接 /research/{tab}，统一回到带 tab 参数的市场专题页。 */
function ResearchPathRedirect() {
  const { tab } = useParams()
  const target = ['type', 'growth', 'managers'].includes(tab || '') ? tab : 'type'
  return <Navigate to={`/research?tab=${target}`} replace />
}

export default function App() {
  return (
    <DashProvider>
      <div className="min-h-full">
        <Sidebar />
        <div className="pl-[218px]">
          <TopBar />
          <main className="px-6 pb-16 pt-5">
            <Routes>
              <Route path="/" element={<Overview />} />
              <Route path="/research" element={<Research />} />
              <Route path="/research/:tab" element={<ResearchPathRedirect />} />
              <Route path="/managers" element={<Navigate to="/research?tab=managers" replace />} />
              <Route path="/funds" element={<Funds />} />
              <Route path="/funds/:fundId" element={<FundDetail />} />
              <Route path="/issues" element={<Issues />} />
              <Route path="/peers" element={<Peers />} />
              <Route path="/managers/:managerId" element={<ManagerDetail />} />
              <Route path="/datacenter" element={<DataCenter />} />
              <Route path="/reports" element={<Reports />} />
            </Routes>
          </main>
        </div>
        <ResearchAssistant />
      </div>
    </DashProvider>
  )
}
