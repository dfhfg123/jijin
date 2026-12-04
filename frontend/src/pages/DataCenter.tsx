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
  const quality = useApi(() => api.quality(), [])
  const runs = useApi(() => api.runs({ limit: 10 }), [])
  const raw = useApi(() => api.rawFiles(), [])
  const live = useApi(() => api.profile(), [])
  const coverage = useApi(() => api.coverage(), [])
  const freshness = useApi(() => api.freshness(), [])
  const recon = useApi(() => api.reconciliation(), [])
  const legacy = useApi(() => api.legacy({ limit: 18 }), [])
  const [latestQ, setLatestQ] = useState('')
  const latest = useApi(() => api.latest({ limit: 30, q: latestQ }), [latestQ])
  const assumptions = useApi(() => api.assumptions(), [])
  const demo = useApi(() => api.demoStatus(), [])
  const demoMode = !!demo.data?.enabled

  const [job, setJob] = useState<'live' | null>(null)
  const [liveMsg, setLiveMsg] = useState<string | null>(null)
  const [pvBusy, setPvBusy] = useState(false)
  const [demoBusy, setDemoBusy] = useState(false)
  const [activeRun, setActiveRun] = useState<string | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [importMsg, setImportMsg] = useState<string | null>(null)
  const timer = useRef<number | null>(null)

  const latestRun = runs.data?.items?.[0]
  const latestChanges = latestRun?.stats?.changes

  const poll = () => {
    runs.reload()
    quality.reload()
    sources.reload()
    live.reload()
    coverage.reload()
    freshness.reload()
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
      const changes = latestRun?.stats?.changes
      const fallback = `任务完成：官方最新月报 ${latestRun?.stats?.profile?.period_end || '—'}，数据已写入当前数据集。`
      setMsg(latestRun.status === 'success'
        ? (changes?.summary ? `任务完成：${changes.summary}` : fallback)
        : `任务失败：${latestRun.log || '请查看运行日志'}`)
    }
  }, [latestRun, job, activeRun])

  const doLivePreview = async () => {
    setErr(null)
    setPvBusy(true)
    setLiveMsg('正在构建预览（AMAC 解析 + 东财缓存重算），约需 30–90 秒…')
    try {
      const r = await api.livePreview({})
      setLiveMsg(`预览完成：官方覆盖 ${r.profile?.period_count ?? '—'} 个月，样本主产品 ${fmtInt(r.profile?.fund_master)} 只，覆盖率 ${fmt(r.profile?.sample_coverage_pct, 2)}%。`)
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

  const doDemoApply = async () => {
    setErr(null)
    setMsg(null)
    setDemoBusy(true)
    try {
      const r = await api.demoApply()
      setMsg(`更新完成：${r.month} 已生效，正在刷新页面…`)
      window.setTimeout(() => window.location.reload(), 1500)
    } catch (e: any) {
      setErr(`更新失败：${e.message}`)
      demo.reload()
    } finally {
      setDemoBusy(false)
    }
  }

  const doImport = async (file: File) => {
    setImportMsg('上传中…')
    try {
      const r = await api.importFile(file)
      setImportMsg(`已导入 ${file.name}：${r.message || r.file || '成功'}。可点击「数据预览」查看影响。`)
      raw.reload()
    } catch (e: any) {
      setImportMsg(`导入失败：${e.message}`)
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="Data Operations"
        hint={{
          title: '数据来源、质量与一键更新',
          body: '导入原始文件 → 校验清洗 → 指标计算 → 更新当前数据集 → 看板自动刷新。图表无需逐页修改即可随新数据变化。',
          points: ['预览会完整重算并与当前数据逐表比对，不改动线上数据', '更新后自动替换当前数据集，全部看板同步刷新', '质量问题按错误/警告/提示分级，可追溯到规则与样本'],
          label: '更新机制',
        }}
        meta={[{ label: '数据截止', value: dayLabel(meta?.latest_stat_date) }]}
        right={demoMode ? (
          <button className="btn btn-primary text-[11px]" onClick={doDemoApply}
            disabled={demoBusy || !!demo.data?.applied}>
            {demoBusy ? '更新中…' : '更新数据'}
          </button>
        ) : (
          <>
            <button className="btn text-[11px]"
              onClick={doLivePreview}
              disabled={!!job || pvBusy}>
              {pvBusy ? '预览构建中…' : '数据预览'}
            </button>
            <button className="btn btn-primary text-[11px]"
              onClick={doLiveUpdate}
              disabled={!!job || pvBusy}>
              {job === 'live' ? '采集执行中…' : '采集并更新数据'}
            </button>
          </>
        )}
      />

      <div className="card px-5 py-4">

        {(msg || err) && (
          <div className={`mt-3 border px-3 py-2 text-[11px] ${err ? 'border-brick/40 bg-brick/5 text-brick' : 'border-accent/30 bg-accent/5 text-accent'}`}>
            {err || msg}
            {job && <span className="ml-2 animate-pulse">●</span>}
          </div>
        )}

        <div className="mt-3 grid grid-cols-2 gap-px border border-line bg-line md:grid-cols-4">
          <Mini label="当前数据" value={meta?.version?.is_sample ? '样例' : '真实数据'} note={`统计截止 ${dayLabel(meta?.latest_stat_date)}`} />
          <Mini label="数据来源" value={meta?.version?.is_sample ? '种子样例' : 'AMAC + 东方财富'} note={meta?.version?.is_sample ? '历史链路' : '官方月报 + 公开接口样本'} />
          <Mini label="质量状态" value={quality.data?.quality?.error ? `${quality.data.quality.error} 项错误` : '通过'} note={`${quality.data?.quality?.warn ?? 0} 项警告 · ${quality.data?.quality?.info ?? 0} 项提示`} tone={quality.data?.quality?.error ? 'text-brick' : 'text-accent'} />
          <Mini label="最近运行" value={latestRun?.status === 'success' ? '成功' : latestRun?.status === 'running' ? '运行中' : latestRun?.status || '—'} note={latestRun?.started_at?.slice(5, 16)} tone={latestRun?.status === 'success' ? 'text-accent' : undefined} />
        </div>
      </div>

      <Card
        eyebrow="数据 SLA"
        title="新鲜度与覆盖检查"
        note="只读检查当前数据：市场月报、产品规模、净值快照、样本覆盖、质量与对账。阈值集中定义，取不到数据按需关注处理。"
        right={<Badge tone={freshness.data?.overall === 'ok' ? 'accent' : freshness.data?.overall === 'error' ? 'brick' : 'gold'}>
          {freshness.data?.overall === 'ok' ? 'SLA 正常' : freshness.data?.overall === 'error' ? 'SLA 异常' : '需关注'}
        </Badge>}
      >
        <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[10.5px] text-muted">
          <span>检查时间 <span className="num text-ink-2">{freshness.data?.as_of || '—'}</span></span>
          <span>通过 <span className="num text-accent">{freshness.data?.summary?.ok ?? 0}</span> · 关注 <span className="num text-[#8A6A2F]">{freshness.data?.summary?.warn ?? 0}</span> · 异常 <span className="num text-brick">{freshness.data?.summary?.error ?? 0}</span></span>
        </div>
        <div className="scroll-thin overflow-x-auto">
          <table className="w-full table-dense min-w-[620px]">
            <thead>
              <tr>
                <th>检查项</th>
                <th>当前值</th>
                <th>阈值</th>
                <th className="text-right">状态</th>
                <th>说明</th>
              </tr>
            </thead>
            <tbody>
              {(freshness.data?.checks || []).map((x: any) => (
                <tr key={x.key}>
                  <td className="text-[11px] text-ink-2">{x.label}</td>
                  <td className="num text-[11px]">{x.display}</td>
                  <td className="text-[10.5px] text-muted">{x.threshold}</td>
                  <td className="text-right">
                    <Badge tone={x.status === 'ok' ? 'accent' : x.status === 'error' ? 'brick' : 'gold'}>
                      {x.status === 'ok' ? '正常' : x.status === 'error' ? '异常' : '关注'}
                    </Badge>
                  </td>
                  <td className="text-[10px] leading-relaxed text-muted">{x.note}</td>
                </tr>
              ))}
              {!(freshness.data?.checks || []).length && (
                <tr><td colSpan={5}><Empty text="暂无 SLA 检查结果" /></td></tr>
              )}
            </tbody>
          </table>
        </div>
        <CaliberNote>滞后天数按系统当前日期与数据期末日计算；产品规模为季度口径，净值取历史净值与快照最大估值日。覆盖率低只说明样本代表性有限，不等于数据错误。</CaliberNote>
      </Card>

      <Card
        eyebrow="真实数据接入"
        title="AMAC 官方月报 + 东方财富公开接口"
        note="市场级使用中基协官方月报；产品级使用东财公开接口的代表性样本。样本加总不等于全市场，首页基金总数采用官方主产品口径。"
        right={<Badge tone={live.data?.is_sample ? 'navy' : 'accent'}>{live.data?.is_sample ? '当前为样例数据' : '当前为真实数据'}</Badge>}
      >
        <div className="grid grid-cols-2 gap-px border border-line bg-line md:grid-cols-4">
          <Mini label="官方统计期间" value={live.data?.profile?.period_start ? `${live.data.profile.period_start} → ${live.data.profile.period_end}` : '—'} note={`${live.data?.profile?.period_count ?? '—'} 期月报`} />
          <Mini label="官方基金总数" value={fmtInt(live.data?.profile?.official_funds)} unit="只" note="主产品口径，剔除清盘" />
          <Mini label="官方全市场规模" value={fmt(live.data?.profile?.market_aum_yi, 1)} unit="亿元" note="AMAC 披露合计" />
          <Mini label="样本覆盖率" value={fmt(live.data?.profile?.sample_coverage_pct, 2)} unit="%" note={`${fmtInt(live.data?.profile?.fund_master)} 只主产品 / ${fmtInt(live.data?.profile?.share_class)} 个份额`} tone="text-accent" />
        </div>
        {!demoMode && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button className="btn text-[11px]" onClick={doLivePreview} disabled={!!job || pvBusy}>{pvBusy ? '预览构建中…' : '真实数据预览'}</button>
            <button className="btn btn-primary text-[11px]" onClick={doLiveUpdate} disabled={!!job}>
              {job === 'live' ? '采集执行中…' : '采集并更新数据'}
            </button>
            <span className="text-[10px] text-muted">采集会限流访问 AMAC 与东方财富公开接口；更新后自动替换当前数据，全部看板同步刷新。</span>
          </div>
        )}
        {liveMsg && <div className="mt-2 border border-accent/30 bg-accent/5 px-3 py-2 text-[10.5px] text-accent">{liveMsg}</div>}
        {!demoMode && <div className="mt-2 border-l-2 border-gold bg-[#FAF8F3] px-3 py-2 text-[10.5px] leading-relaxed text-ink-2">
          <span className="font-medium text-ink">为什么更新后市场总量可能没变：</span>
          官方月报按月发布，当前最新仍为 <span className="num">{live.data?.profile?.period_end || '—'}</span>。
          若这次采集没有出现新的官方月份，总规模、基金数量、管理人数量就应当保持不变，这不是更新失败。
          产品净值快照目前已到 <span className="num">{latest.data?.items?.[0]?.stat_date || '—'}</span>，这类日更数据仍会继续更新。
          {latestChanges?.summary && <span className="mt-1 block text-accent">最近一次更新：{latestChanges.summary}</span>}
        </div>}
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

      <div className="grid grid-cols-1 gap-4">
        <Card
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

      <div className="grid grid-cols-1 gap-4">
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
          <CaliberNote>所有问题记录写入 data_quality_issue 表，可回溯到触发的原始行。</CaliberNote>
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
                {!(latest.data?.items || []).length && <tr><td colSpan={6}><Empty text="当前数据无快照或未命中" /></td></tr>}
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
                {!(legacy.data?.items || []).length && <tr><td colSpan={4}><Empty text="当前数据无旧口径数据" /></td></tr>}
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
