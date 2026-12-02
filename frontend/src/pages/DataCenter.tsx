import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useApi } from '../lib/useApi'
import { useDash } from '../lib/store'
import { Badge, CaliberNote, Card, Empty, ErrorBox, Loading, NumCell, PageHeader } from '../components/ui'
import { dayLabel, fmt, fmtInt, severityTone } from '../lib/format'

const CAT_LABEL: Record<string, string> = {
  MMF: '货币市场型', BOND: '债券型', EQUITY: '股票型', HYBRID: '混合型', FOF: 'FOF', OTHER: '其他基金',
}

export default function DataCenter() {
  const { meta } = useDash()
  const sources = useApi(() => api.sources(), [])
  const versions = useApi(() => api.versions(), [])
  const quality = useApi(() => api.quality(), [])
  const runs = useApi(() => api.runs({ limit: 10 }), [])
  const raw = useApi(() => api.rawFiles(), [])
  const live = useApi(() => api.profile(), [])
  const coverage = useApi(() => api.coverage(), [])
  const recon = useApi(() => api.reconciliation(), [])
  const legacy = useApi(() => api.legacy({ limit: 18 }), [])
  const [latestQ, setLatestQ] = useState('')
  const latest = useApi(() => api.latest({ limit: 30, q: latestQ }), [latestQ])
  const assumptions = useApi(() => api.assumptions(), [])

  const [job, setJob] = useState<'preview' | 'update' | 'live' | null>(null)
  const [liveMsg, setLiveMsg] = useState<string | null>(null)
  const [pvBusy, setPvBusy] = useState(false)
  const [activeRun, setActiveRun] = useState<string | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [importMsg, setImportMsg] = useState<string | null>(null)
  const [showPreview, setShowPreview] = useState(true)
  const timer = useRef<number | null>(null)

  const latestRun = runs.data?.items?.[0]

  const poll = () => {
    runs.reload()
    versions.reload()
    quality.reload()
    sources.reload()
    live.reload()
    coverage.reload()
    recon.reload()
    legacy.reload()
    latest.reload()
  }

  useEffect(() => {
    if (!job) return
    timer.current = window.setInterval(poll, job === 'live' ? 5000 : 1800)
    const stop = window.setTimeout(() => {
      if (timer.current) window.clearInterval(timer.current)
      setJob(null)
      setMsg('任务已提交后台执行。若状态仍未完成，可稍后刷新本页查看运行记录。')
    }, job === 'live' ? 900000 : 90000)
    return () => {
      if (timer.current) window.clearInterval(timer.current)
      window.clearTimeout(stop)
    }
  }, [job])

  useEffect(() => {
    if (job && latestRun && activeRun && latestRun.run_id === activeRun
        && (latestRun.status === 'success' || latestRun.status === 'failed')) {
      if (timer.current) window.clearInterval(timer.current)
      setJob(null)
      setMsg(latestRun.status === 'success' ? '任务完成：数据版本已更新，全部看板已自动切换到新版本。' : `任务失败：${latestRun.log || '请查看运行日志'}`)
    }
  }, [latestRun, job, activeRun])

  const doPreview = async () => {
    setErr(null)
    setMsg(null)
    try {
      const r = await api.preview()
      setActiveRun(r.run_id)
      setJob('preview')
      setMsg(r.message)
    } catch (e: any) {
      setErr(e.message)
    }
  }

  const doUpdate = async () => {
    setErr(null)
    setMsg(null)
    try {
      const r = await api.update({ mode: 'incremental' })
      setActiveRun(r.run_id)
      setJob('update')
      setMsg(r.message)
    } catch (e: any) {
      setErr(e.message)
    }
  }

  const doLivePreview = async () => {
    setErr(null)
    setPvBusy(true)
    setLiveMsg('正在构建预览（AMAC 解析 + 东财缓存重算），约需 30–90 秒…')
    try {
      const r = await api.livePreview({})
      setLiveMsg(`预览完成：官方覆盖 ${r.profile?.period_count ?? '—'} 个月，样本主产品 ${fmtInt(r.profile?.fund_master)} 只，覆盖率 ${fmt(r.profile?.sample_coverage_pct, 2)}%；指纹${r.same_as_active ? '与生效版本一致' : '已变化'}。`)
      coverage.reload()
      recon.reload()
    } catch (e: any) {
      setErr(e.message)
      setLiveMsg(null)
    } finally {
      setPvBusy(false)
    }
  }

  const doLiveUpdate = async () => {
    setErr(null)
    setLiveMsg(null)
    try {
      const r = await api.liveUpdate({ limit: 1200, amac_months: 90, activate: true })
      setActiveRun(r.run_id)
      setJob('live')
      setMsg(r.message)
    } catch (e: any) {
      setErr(e.message)
    }
  }

  const doImport = async (file: File) => {
    setImportMsg('上传中…')
    try {
      const r = await api.importFile(file)
      setImportMsg(`已导入 ${file.name}：${r.message || r.file || '成功'}。可执行「更新预览」查看影响。`)
      raw.reload()
    } catch (e: any) {
      setImportMsg(`导入失败：${e.message}`)
    }
  }

  const preview = latestRun?.preview

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="Data Operations"
        hint={{
          title: '数据版本、质量与一键更新',
          body: '导入原始文件 → 校验清洗 → 指标计算 → 生成新版本 → 切换看板。看板只按「生效版本」读取，图表无需逐页修改即可随新数据刷新。',
          points: ['预览会完整重算并与生效版本逐表比对，不改动线上数据', '每次更新写入新版本，可回切/删除归档版本', '质量问题按错误/警告/提示分级，可追溯到规则与样本'],
          label: '更新机制',
        }}
        meta={[{ label: '生效版本', value: meta?.version?.version_no ? `V${String(meta.version.version_no).padStart(3, '0')}` : '—' }]}
        right={
          <>
            <button className="btn text-[11px]"
              onClick={meta?.version?.is_sample ? doPreview : doLivePreview}
              disabled={!!job || pvBusy}>
              {pvBusy ? '预览构建中…' : job === 'preview' ? '预览计算中…' : meta?.version?.is_sample ? '更新预览' : '真实数据预览'}
            </button>
            <button className="btn btn-primary text-[11px]"
              onClick={meta?.version?.is_sample ? doUpdate : doLiveUpdate}
              disabled={!!job || pvBusy}>
              {job === 'live' ? '采集执行中…' : job === 'update' ? '更新执行中…' : meta?.version?.is_sample ? '一键更新数据' : '采集并生成新版本'}
            </button>
          </>
        }
      />

      <div className="card px-5 py-4">

        {(msg || err) && (
          <div className={`mt-3 border px-3 py-2 text-[11px] ${err ? 'border-brick/40 bg-brick/5 text-brick' : 'border-accent/30 bg-accent/5 text-accent'}`}>
            {err || msg}
            {job && <span className="ml-2 animate-pulse">●</span>}
          </div>
        )}

        <div className="mt-3 grid grid-cols-2 gap-px border border-line bg-line md:grid-cols-4">
          <Mini label="生效版本" value={meta?.version?.version_id?.slice(0, 16) || '—'} note={`统计期 ${dayLabel(meta?.latest_stat_date)}`} />
          <Mini label="版本数量" value={fmtInt(versions.data?.items?.length)} unit="个" note="含归档版本" />
          <Mini label="质量状态" value={quality.data?.quality?.error ? `${quality.data.quality.error} 项错误` : '通过'} note={`${quality.data?.quality?.warn ?? 0} 项警告 · ${quality.data?.quality?.info ?? 0} 项提示`} tone={quality.data?.quality?.error ? 'text-brick' : 'text-accent'} />
          <Mini label="最近运行" value={latestRun?.status === 'success' ? '成功' : latestRun?.status === 'running' ? '运行中' : latestRun?.status || '—'} note={latestRun?.started_at?.slice(5, 16)} tone={latestRun?.status === 'success' ? 'text-accent' : undefined} />
        </div>
      </div>

      <Card
        eyebrow="真实数据接入"
        title="AMAC 官方月报 + 东方财富公开接口"
        note="市场级使用中基协官方月报；产品级使用东财公开接口的代表性样本。样本加总不等于全市场，首页基金总数采用官方主产品口径。"
        right={<Badge tone={live.data?.is_sample ? 'navy' : 'accent'}>{live.data?.is_sample ? '当前为样例版本' : '当前为真实数据版本'}</Badge>}
      >
        <div className="grid grid-cols-2 gap-px border border-line bg-line md:grid-cols-4">
          <Mini label="官方统计期间" value={live.data?.profile?.period_start ? `${live.data.profile.period_start} → ${live.data.profile.period_end}` : '—'} note={`${live.data?.profile?.period_count ?? '—'} 期月报`} />
          <Mini label="官方基金总数" value={fmtInt(live.data?.profile?.official_funds)} unit="只" note="主产品口径，剔除清盘" />
          <Mini label="官方全市场规模" value={fmt(live.data?.profile?.market_aum_yi, 1)} unit="亿元" note="AMAC 披露合计" />
          <Mini label="样本覆盖率" value={fmt(live.data?.profile?.sample_coverage_pct, 2)} unit="%" note={`${fmtInt(live.data?.profile?.fund_master)} 只主产品 / ${fmtInt(live.data?.profile?.share_class)} 个份额`} tone="text-accent" />
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button className="btn text-[11px]" onClick={doLivePreview} disabled={!!job || pvBusy}>{pvBusy ? '预览构建中…' : '真实数据预览'}</button>
          <button className="btn btn-primary text-[11px]" onClick={doLiveUpdate} disabled={!!job}>
            {job === 'live' ? '采集执行中…' : '采集并生成新版本'}
          </button>
          <span className="text-[10px] text-muted">采集会限流访问 AMAC 与东方财富公开接口；写入新版本后自动切换，原样例链路保留可回切。</span>
        </div>
        {liveMsg && <div className="mt-2 border border-accent/30 bg-accent/5 px-3 py-2 text-[10.5px] text-accent">{liveMsg}</div>}
        <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
          <div className="border border-line p-2.5">
            <div className="label-eyebrow">六分类覆盖率（官方 vs 样本）</div>
            <table className="mt-1 w-full table-dense">
              <thead><tr><th>分类</th><th className="text-right">样本只数</th><th className="text-right">覆盖率</th></tr></thead>
              <tbody>
                {(coverage.data?.items || []).filter((x: any) => x.scope === 'category').map((x: any) => (
                  <tr key={x.key}>
                    <td className="text-[10.5px]">{CAT_LABEL[x.key] || x.key}</td>
                    <td className="num text-right">{fmtInt(x.tracked_count)} / {fmtInt(x.official_count)}</td>
                    <td className="num text-right">{fmt(x.coverage_pct, 2)}%</td>
                  </tr>
                ))}
                {(coverage.data?.items || []).filter((x: any) => x.scope === 'manager').map((x: any) => (
                  <tr key="manager" className="text-muted">
                    <td className="text-[10.5px]">管理人（按家数）</td>
                    <td className="num text-right">{fmtInt(x.tracked_count)} / {fmtInt(x.official_count)}</td>
                    <td className="num text-right">{fmt(x.coverage_pct, 2)}%</td>
                  </tr>
                ))}
                {!(coverage.data?.items || []).length && <tr><td colSpan={3}><Empty text="暂无覆盖率数据" /></td></tr>}
              </tbody>
            </table>
          </div>
          <div className="border border-line p-2.5">
            <div className="label-eyebrow">官方口径对账</div>
            <table className="mt-1 w-full table-dense">
              <thead><tr><th>检查</th><th className="text-right">差异</th><th className="text-right">结果</th></tr></thead>
              <tbody>
                {(recon.data?.items || []).map((x: any) => (
                  <tr key={x.check_code}>
                    <td className="num text-[10px] text-ink-2">{x.check_code}</td>
                    <td className="num text-right">{x.diff_pct == null ? '—' : `${fmt(x.diff_pct, 4)}%`}</td>
                    <td className="text-right"><Badge tone={x.status === 'pass' ? 'accent' : x.status === 'warn' ? 'gold' : 'brick'}>{x.status}</Badge></td>
                  </tr>
                ))}
                {!(recon.data?.items || []).length && <tr><td colSpan={3}><Empty text="暂无对账结果" /></td></tr>}
              </tbody>
            </table>
          </div>
        </div>
        <CaliberNote>AMAC 2025-11 起按六分类披露；更早月份保留封闭式/开放式旧口径，两套口径不能直接相加。QDII 归入“其他基金”的区域标签，不重复计入股票型。分类覆盖率为规模口径，管理人为家数口径。</CaliberNote>
      </Card>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-5">
        <Card
          className="xl:col-span-3"
          eyebrow="样例/文件导入链路"
          title="CSV 标准层更新（回归与离线导入）"
          note="当前生效为真实数据时，此链路不会自动覆盖线上版本；用于样例回归、人工 CSV 导入与离线验收。真实数据采集请使用上方入口。"
          right={<Badge tone={job ? 'gold' : 'accent'}>{job ? '后台执行中' : '空闲'}</Badge>}
        >
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div className="border border-line p-3">
              <div className="flex items-center justify-between">
                <span className="text-[12px] text-ink">样例链路预览</span>
                <button className="btn text-[10.5px]" onClick={doPreview} disabled={!!job}>运行</button>
              </div>
              <p className="mt-1 text-[10.5px] leading-relaxed text-muted">读取 data/raw CSV，完整重算并与生效版本逐表比对，不改动线上数据。</p>
            </div>
            <div className="border border-line p-3">
              <div className="flex items-center justify-between">
                <span className="text-[12px] text-ink">样例链路更新</span>
                <button className="btn text-[10.5px]" onClick={doUpdate} disabled={!!job}>运行</button>
              </div>
              <p className="mt-1 text-[10.5px] leading-relaxed text-muted">增量读取新增/变更 CSV；成功后切换版本，可用于回切样例或验证导入字段。</p>
            </div>
          </div>

          {latestRun && (
            <div className="mt-3 border border-line">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-[#F7F4EC] px-3 py-1.5 text-[11px]">
                <span className="num text-ink-2">{latestRun.run_id}</span>
                <span className="text-muted">{latestRun.mode === 'preview' ? '预览' : '更新'} · {latestRun.trigger} · {latestRun.started_at}</span>
                <Badge tone={latestRun.status === 'success' ? 'accent' : latestRun.status === 'failed' ? 'brick' : 'gold'}>{latestRun.stage || latestRun.status}</Badge>
              </div>
              <div className="px-3 py-2">
                <div className="h-1.5 w-full bg-[#EEEADF]">
                  <div className="h-full bg-accent transition-all" style={{ width: `${latestRun.progress ?? 0}%` }} />
                </div>
                <div className="mt-1.5 flex items-center justify-between text-[10px] text-muted">
                  <span>{latestRun.log || '—'}</span>
                  <span className="num">{latestRun.progress ?? 0}%</span>
                </div>
                {latestRun.stats && Object.keys(latestRun.stats).length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {Object.entries(latestRun.stats).slice(0, 12).map(([k, v]: any) => (
                      <span key={k} className="chip">
                        {k}: <span className="num text-ink-2">{typeof v === 'number' ? fmtInt(v) : String(v)}</span>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {preview && (
            <div className="mt-3">
              <button className="mb-1.5 text-[11px] text-accent hover:underline" onClick={() => setShowPreview(!showPreview)}>
                {showPreview ? '收起' : '展开'}最近一次预览结果
              </button>
              {showPreview && (
                <div className="border border-line">
                  {preview.diff?.totals ? (
                    <div className="grid grid-cols-2 gap-px bg-line md:grid-cols-4">
                      {[
                        ['新增', preview.diff.totals.added, 'text-accent'],
                        ['更新', preview.diff.totals.updated, 'text-navy'],
                        ['剔除', preview.diff.totals.removed, 'text-brick'],
                        ['未变化', preview.diff.totals.unchanged, 'text-muted'],
                      ].map(([label, v, tone]: any) => (
                        <div key={label} className="bg-surface px-3 py-2">
                          <div className="text-[10px] uppercase tracking-[0.12em] text-muted">{label}</div>
                          <div className={`num mt-0.5 text-[16px] ${tone}`}>{fmtInt(v ?? 0)}</div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="px-3 py-2 text-[11px] text-muted">当期为首个版本，无对比基准。</div>
                  )}
                  {Array.isArray(preview.diff?.tables) && preview.diff.tables.length > 0 && (
                    <table className="w-full table-dense">
                      <thead>
                        <tr><th>指标表</th><th className="text-right">旧行数</th><th className="text-right">新行数</th><th className="text-right">新增</th><th className="text-right">更新</th><th className="text-right">剔除</th></tr>
                      </thead>
                      <tbody>
                        {preview.diff.tables.map((t: any) => (
                          <tr key={t.table}>
                            <td className="text-[11px] text-ink-2">{t.label || t.table}</td>
                            <td className="num text-right text-muted">{fmtInt(t.old_rows)}</td>
                            <td className="num text-right">{fmtInt(t.new_rows)}</td>
                            <td className="num text-right text-accent">{fmtInt(t.added)}</td>
                            <td className="num text-right text-navy">{fmtInt(t.updated)}</td>
                            <td className="num text-right text-brick">{fmtInt(t.removed)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line px-3 py-1.5 text-[10px] text-muted">
                    <span>统计期 {dayLabel(preview.stat_period)}</span>
                    <span>下一版本号 V{String(preview.next_version_no ?? 0).padStart(3, '0')}</span>
                    <span>{preview.same_as_active ? '原始指纹与生效版本一致' : '原始指纹已变化'}</span>
                    <span className="num">质量 {preview.quality?.error ?? 0}E / {preview.quality?.warn ?? 0}W / {preview.quality?.info ?? 0}I</span>
                  </div>
                  {Array.isArray(preview.warnings) && preview.warnings.length > 0 && (
                    <ul className="border-t border-line bg-gold/5 px-3 py-1.5">
                      {preview.warnings.map((w: string, i: number) => (
                        <li key={i} className="text-[10px] leading-relaxed text-[#8A6A2F]">· {w}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
          )}
          <CaliberNote>更新为幂等操作：同一批原始文件重复执行不会产生重复记录；原始层文件保持不变，所有清洗与指标结果按版本隔离。</CaliberNote>
        </Card>

        <Card
          className="xl:col-span-2"
          eyebrow="原始层"
          title="原始文件与导入"
          note={`增量文件放入 ${raw.data?.incoming_dir || 'data/raw/incoming'}，或在此上传 CSV。`}
          right={<Badge tone="navy">{(raw.data?.items || []).length} 个文件</Badge>}
        >
          <label className="flex cursor-pointer items-center justify-between gap-3 border border-dashed border-line-strong bg-[#FAF8F3] px-3 py-2.5 hover:border-accent">
            <span className="text-[11px] text-ink-2">上传 CSV（文件名需以表名开头，如 <span className="num">funds_202610.csv</span>）</span>
            <span className="btn text-[10.5px]">选择文件</span>
            <input type="file" accept=".csv" className="hidden" onChange={(e) => e.target.files?.[0] && doImport(e.target.files[0])} />
          </label>
          {importMsg && <p className="mt-1.5 text-[10.5px] text-ink-2">{importMsg}</p>}

          <div className="scroll-thin mt-2 max-h-[300px] overflow-y-auto">
            <table className="w-full table-dense">
              <thead>
                <tr><th>文件</th><th>表</th><th className="text-right">大小</th><th className="text-right">层</th></tr>
              </thead>
              <tbody>
                {(raw.data?.items || []).map((f: any) => (
                  <tr key={f.path}>
                    <td className="max-w-[150px] truncate text-[11px] text-ink-2" title={f.file}>{f.file}</td>
                    <td className="text-[10.5px] text-muted">{f.table}</td>
                    <td className="num text-right text-[10.5px]">{fmt(f.size_kb, 1)} KB</td>
                    <td className="text-right"><Badge tone={f.layer === 'incoming' ? 'gold' : 'neutral'}>{f.layer === 'incoming' ? '增量' : '基准'}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Card eyebrow="数据版本" title="版本列表与切换" note="切换版本后，全部看板立即按所选版本重算展示，无需修改图表配置。">
          {(versions.data?.items || []).map((v: any) => (
            <div key={v.version_id} className={`mb-2 border px-3 py-2 ${v.is_active ? 'border-accent bg-accent/5' : 'border-line'}`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="num text-[12px] text-ink">V{String(v.version_no).padStart(3, '0')}</span>
                    <span className="text-[11px] text-ink-2">{v.label}</span>
                    {v.is_active ? <Badge tone="accent">生效中</Badge> : <Badge tone="neutral">{v.status}</Badge>}
                    {v.is_sample ? <Badge tone="navy">样例</Badge> : null}
                  </div>
                  <div className="num mt-0.5 text-[10px] text-muted">
                    {v.version_id} · 统计期 {v.stat_period} · 创建 {v.created_at}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-[10px] text-muted">错误 {v.quality?.error ?? 0} / 警告 {v.quality?.warn ?? 0}</span>
                  {!v.is_active && (
                    <>
                      <button className="btn text-[10.5px]" onClick={async () => { await api.activateVersion(v.version_id); versions.reload(); window.location.reload() }}>切换</button>
                      <button className="btn btn-ghost text-[10.5px] text-brick" onClick={async () => { await api.removeVersion(v.version_id); versions.reload() }}>删除</button>
                    </>
                  )}
                </div>
              </div>
            </div>
          ))}
          {versions.loading && <Loading />}
        </Card>

        <Card eyebrow="数据源" title="接入的数据源与分层" note={sources.data?.disclaimer}>
          <table className="w-full table-dense">
            <thead>
              <tr><th>数据源</th><th>类型</th><th>覆盖</th><th className="text-right">频率</th><th className="text-right">状态</th></tr>
            </thead>
            <tbody>
              {(sources.data?.items || []).map((s: any) => (
                <tr key={s.source_id}>
                  <td>
                    <div className="text-[11px] text-ink-2">{s.source_name}</div>
                    <div className="num text-[9.5px] text-muted">{s.source_id}</div>
                  </td>
                  <td className="text-[10.5px] text-muted">{s.layer}</td>
                  <td className="max-w-[200px] text-[10.5px] leading-snug text-muted">
                    {s.coverage}
                    {s.license_note && <div className="mt-0.5 text-[9px] leading-snug text-muted/80">{s.license_note}</div>}
                  </td>
                  <td className="num text-right text-[10.5px]">{s.update_freq}</td>
                  <td className="text-right"><Badge tone={s.status === 'active' || s.status === '可用' ? 'accent' : 'gold'}>{s.status}</Badge></td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="mt-3 grid grid-cols-2 gap-2 border-t border-line pt-2">
            {(sources.data?.layers || []).map((l: any) => (
              <div key={l.name}>
                <div className="text-[10px] uppercase tracking-[0.12em] text-muted">{l.name}</div>
                <div className="text-[10.5px] leading-snug text-ink-2">{l.desc}</div>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-5">
        <Card className="xl:col-span-2" eyebrow="质量检查" title="七项校验与结果" note={quality.data?.note}>
          <div className="grid grid-cols-2 gap-2">
            {(quality.data?.checks || []).map((c: any) => (
              <div key={c.code} className={`border px-2.5 py-2 ${severityTone[c.status] || 'border-line'}`}>
                <div className="flex items-center justify-between">
                  <span className="text-[11px]">{c.name}</span>
                  <span className="text-[9px] uppercase">{c.status}</span>
                </div>
                <div className="mt-0.5 text-[9.5px] leading-snug opacity-80">{c.desc}</div>
              </div>
            ))}
          </div>
          <div className="mt-3 border-t border-line pt-2">
            <div className="label-eyebrow">指标层行数</div>
            <div className="mt-1 grid grid-cols-2 gap-x-3 gap-y-0.5">
              {(quality.data?.tables || []).map((t: any) => (
                <div key={t.table} className="flex justify-between text-[10px]">
                  <span className="num text-muted">{t.table.replace('fact_', '').replace('dim_', '')}</span>
                  <span className="num text-ink-2">{fmtInt(t.rows)}</span>
                </div>
              ))}
            </div>
          </div>
        </Card>

        <Card className="xl:col-span-3" eyebrow="质量问题清单" title="按严重程度分级" note="错误级记录已从指标计算中剔除；警告与提示保留但标注。">
          <table className="w-full table-dense">
            <thead>
              <tr><th>级别</th><th>规则</th><th className="text-right">影响行数</th><th>说明</th></tr>
            </thead>
            <tbody>
              {(quality.data?.issues || []).map((i: any, idx: number) => (
                <tr key={idx}>
                  <td><Badge tone={i.severity === 'error' ? 'brick' : i.severity === 'warn' ? 'gold' : 'navy'}>{i.severity}</Badge></td>
                  <td className="num text-[10.5px] text-ink-2">{i.rule_code}</td>
                  <td className="num text-right">{fmtInt(i.affected_rows)}</td>
                  <td className="max-w-[260px] text-[10.5px] leading-snug text-muted">{i.message}</td>
                </tr>
              ))}
              {!(quality.data?.issues || []).length && <tr><td colSpan={4}><Empty text="本期无质量问题" /></td></tr>}
            </tbody>
          </table>
          <CaliberNote>所有问题记录写入 data_quality_issue 表，随版本留存，可回溯到触发的原始行。</CaliberNote>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-5">
        <Card className="xl:col-span-3" eyebrow="最新净值快照" title="全市场最新估值日快照" note={latest.data?.note}
          right={<Badge tone="navy">{fmtInt(latest.data?.total)} 条</Badge>}>
          <div className="mb-2 flex items-center gap-2">
            <input className="field w-full max-w-[260px]" placeholder="按代码 / 简称检索，回车确认"
              defaultValue={latestQ} onKeyDown={(e) => { if (e.key === 'Enter') setLatestQ((e.target as HTMLInputElement).value.trim()) }} />
            {latestQ && <button className="btn btn-ghost text-[10px]" onClick={() => setLatestQ('')}>清除</button>}
          </div>
          <div className="scroll-thin max-h-[260px] overflow-y-auto">
            <table className="w-full table-dense">
              <thead><tr><th>代码</th><th>简称</th><th>分类</th><th className="text-right">单位净值</th><th className="text-right">累计净值</th><th className="text-right">日涨跌</th></tr></thead>
              <tbody>
                {(latest.data?.items || []).map((x: any) => (
                  <tr key={x.share_code}>
                    <td className="num text-[10.5px]">{x.share_code}</td>
                    <td className="max-w-[170px] truncate text-[10.5px] text-ink-2" title={x.fund_name}>{x.fund_name}</td>
                    <td className="text-[10px] text-muted">{x.category_code}</td>
                    <td className="num text-right">{fmt(x.nav, 4)}</td>
                    <td className="num text-right">{fmt(x.nav_accum, 4)}</td>
                    <td className={`num text-right ${(x.daily_return ?? 0) >= 0 ? 'text-accent' : 'text-brick'}`}>{fmt(x.daily_return, 2)}%</td>
                  </tr>
                ))}
                {!(latest.data?.items || []).length && <tr><td colSpan={6}><Empty text="当前版本无快照或未命中" /></td></tr>}
              </tbody>
            </table>
          </div>
        </Card>
        <Card className="xl:col-span-2" eyebrow="旧口径" title="封闭式 / 开放式结构" note={legacy.data?.note}>
          <div className="scroll-thin max-h-[260px] overflow-y-auto">
            <table className="w-full table-dense">
              <thead><tr><th>统计期</th><th>段</th><th className="text-right">只数</th><th className="text-right">规模</th></tr></thead>
              <tbody>
                {(legacy.data?.items || []).map((x: any, i: number) => (
                  <tr key={`${x.stat_date}-${x.segment_code}-${i}`}>
                    <td className="num text-[10px] text-muted">{x.stat_date}</td>
                    <td className="text-[10.5px]">{x.segment_code}</td>
                    <td className="num text-right">{fmtInt(x.fund_count)}</td>
                    <td className="num text-right">{fmt(x.aum_yi, 1)}</td>
                  </tr>
                ))}
                {!(legacy.data?.items || []).length && <tr><td colSpan={4}><Empty text="当前版本无旧口径数据" /></td></tr>}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      <Card eyebrow="口径与假设" title="统计口径、计算方式与已知限制" note="以下内容同时随导出文件下发，避免引用时丢失口径。">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {(assumptions.data?.notes || []).map((n: any, i: number) => (
            <div key={i} className="flex gap-2 border-l-2 border-line-strong pl-3">
              <span className="num shrink-0 text-[10px] text-muted">{String(i + 1).padStart(2, '0')}</span>
              <p className="text-[10.5px] leading-relaxed text-ink-2">{typeof n === 'string' ? n : n.text || n.desc}</p>
            </div>
          ))}
        </div>
        <CaliberNote>{assumptions.data?.disclaimer}</CaliberNote>
      </Card>
    </div>
  )
}

function Mini({ label, value, unit, note, tone }: { label: string; value: React.ReactNode; unit?: string; note?: string; tone?: string }) {
  return (
    <div className="bg-surface px-3 py-2.5">
      <div className="text-[10px] uppercase tracking-[0.12em] text-muted">{label}</div>
      <div className="mt-1 flex items-baseline gap-1">
        <span className={`num text-[15px] leading-none ${tone || 'text-ink'}`}>{value}</span>
        {unit && <span className="text-[9.5px] text-muted">{unit}</span>}
      </div>
      {note && <div className="mt-1 truncate text-[9.5px] text-muted">{note}</div>}
    </div>
  )
}
