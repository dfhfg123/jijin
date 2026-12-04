"""真实数据版本执行器：采集 → 校验 → 指标 → 版本化 → 切换。"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
import tempfile
import traceback
from datetime import datetime
from pathlib import Path

import pandas as pd

from app.config import DB_PATH
from app.database import active_version, connect, init_db, new_version_id, prune_versions
from app.pipeline import metrics
from app.pipeline.live.build import build_dataset
from app.pipeline.live import amac, eastmoney, universe  # noqa: F401  (便于外部引用)
from app.pipeline.runner import _diff, _write_version

LIVE_MODE = "live"


def _jsonable(obj):
    """把 NaN/Inf 转成 None，保证 API 返回严格 JSON。"""
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    return obj


def _run_row(run_id: str, mode: str, trigger: str) -> None:
    init_db()
    conn = connect()
    with conn:
        conn.execute("INSERT INTO ingest_run(run_id,mode,trigger,started_at,status,stage,progress,log) "
                     "VALUES(?,?,?,?,?,?,?,?)",
                     (run_id, mode, trigger, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                      "running", "初始化", 1, ""))
    conn.close()


def _update_run(run_id: str, progress: int, stage: str, log: str | None = None,
                status: str | None = None, extra: dict | None = None) -> None:
    sets = ["progress=?", "stage=?"]
    vals: list = [progress, stage]
    if log:
        sets.append("log=COALESCE(log,'')||?")
        vals.append(f"[{datetime.now():%H:%M:%S}] {log}\n")
    if status:
        sets.append("status=?")
        vals.append(status)
        sets.append("finished_at=?")
        vals.append(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    for k, v in (extra or {}).items():
        sets.append(f"{k}=?")
        vals.append(json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
    vals.append(run_id)
    conn = connect()
    try:
        with conn:
            conn.execute(f"UPDATE ingest_run SET {','.join(sets)} WHERE run_id=?", vals)
    finally:
        conn.close()


def _source_rows(snapshots: list[dict], version_id: str) -> pd.DataFrame:
    rows = []
    for s in snapshots:
        sid = f"{version_id}:{s['source_id']}:{s['content_sha256'][:10]}:{s['fetched_at']}"
        rows.append(dict(snapshot_id=sid, source_id=s["source_id"], url=s.get("url"),
                         fetched_at=s["fetched_at"], published_at=s.get("published_at"),
                         http_status=s.get("http_status"), content_sha256=s.get("content_sha256"),
                         parser_version=s.get("parser_version"), storage_path=s.get("storage_path"),
                         rows=s.get("rows"), note=s.get("note")))
    return pd.DataFrame(rows)


def _fingerprint(dataset: dict) -> str:
    h = hashlib.sha256()
    for s in sorted(dataset["snapshots"], key=lambda x: (x["source_id"], x.get("url") or "")):
        h.update(str(s.get("content_sha256") or "").encode())
    h.update(str(dataset["stats"].get("tracked_master")).encode())
    return h.hexdigest()[:16]


def _db_max_date(conn, table: str, column: str, version_id: str) -> str | None:
    try:
        row = conn.execute(
            f"SELECT MAX({column}) AS d FROM {table} WHERE version_id=?", (version_id,)
        ).fetchone()
        return str(row["d"]) if row and row["d"] else None
    except Exception:
        return None


def _prior_facts(conn, act) -> dict | None:
    if not act:
        return None
    vid = act["version_id"]
    return dict(
        version_id=vid,
        stat_period=act["stat_period"],
        latest_nav_date=_db_max_date(conn, "fact_fund_nav", "nav_date", vid),
        latest_snapshot_date=_db_max_date(conn, "fact_fund_latest", "stat_date", vid),
        latest_issue_start=_db_max_date(conn, "fact_issue_market", "issue_start", vid),
        latest_establish_date=_db_max_date(conn, "fact_issue_market", "establish_date", vid),
    )


def _frame_max_date(df, column: str) -> str | None:
    if df is None or df.empty or column not in df.columns:
        return None
    s = pd.to_datetime(df[column], errors="coerce").dropna()
    return s.max().strftime("%Y-%m-%d") if len(s) else None


def _build_changes(prior: dict | None, current: dict) -> dict:
    """记录本次更新前后的事实日期，解释“更新成功但市场总量没变”。"""
    if not prior:
        summary = (f"首次构建当前数据：官方统计期 {current['stat_period']}，"
                   f"产品净值截至 {current['latest_nav_date'] or '—'}。")
    else:
        official_changed = prior.get("stat_period") != current.get("stat_period")
        nav_changed = prior.get("latest_nav_date") != current.get("latest_nav_date")
        issue_changed = prior.get("latest_issue_start") != current.get("latest_issue_start")
        parts: list[str] = []
        if official_changed:
            parts.append(f"AMAC 官方月报由 {prior.get('stat_period') or '—'} 更新至 "
                         f"{current.get('stat_period') or '—'}，市场总量与结构指标已刷新")
        else:
            parts.append(f"AMAC 官方最新月报仍为 {current.get('stat_period') or '—'}，"
                         "市场总量、基金数量等官方指标不变")
        if nav_changed:
            parts.append(f"产品净值由 {prior.get('latest_nav_date') or '—'} 更新至 "
                         f"{current.get('latest_nav_date') or '—'}")
        else:
            parts.append(f"产品净值仍截至 {current.get('latest_nav_date') or '—'}，无新增净值")
        if issue_changed:
            parts.append(f"新发事件更新至 {current.get('latest_issue_start') or '—'}")
        summary = "；".join(parts) + "。"
    return dict(before=prior, after=current,
                market_period_changed=bool(prior and prior.get("stat_period") != current.get("stat_period")),
                nav_extended=bool(not prior or prior.get("latest_nav_date") != current.get("latest_nav_date")),
                issue_extended=bool(not prior or prior.get("latest_issue_start") != current.get("latest_issue_start")),
                summary=summary)


def run_live_update(trigger: str = "manual", activate: bool = True, limit: int = 1200,
                    amac_months: int = 90, force_bulk: bool = False,
                    force_deep: bool = False, run_id: str | None = None) -> str:
    run_id = run_id or f"L{datetime.now().strftime('%Y%m%d%H%M%S')}"
    _run_row(run_id, LIVE_MODE, trigger)
    stage_map = {"AMAC 市场月报": (5, 25), "东财批量端点": (25, 35),
                 "产品深度抓取": (35, 88), "整理标准层": (88, 93)}

    def progress(stage: str, done: int, total: int, msg: str = ""):
        lo, hi = stage_map.get(stage, (90, 95))
        pct = lo + int((hi - lo) * (done / max(total, 1)))
        _update_run(run_id, min(95, pct), stage, msg or None)

    try:
        _update_run(run_id, 3, "初始化", "启动真实数据采集：AMAC 官方月报 + 东财产品接口")
        dataset = build_dataset(limit=limit, amac_months=amac_months,
                                force_bulk=force_bulk, force_deep=force_deep,
                                progress=progress)
        _update_run(run_id, 93, "校验与指标", "执行字段/日期/主键/参照完整性/分类/对账校验")
        quality = dataset["quality"]
        tables = dataset["tables"]
        recon = tables.get("reconciliation_result")
        failed_checks = int((recon["status"] == "fail").sum()) if recon is not None and not recon.empty else 0
        if failed_checks:
            activate = False
            _update_run(run_id, 94, "校验未通过", f"{failed_checks} 项对账失败，当前数据不会被替换")

        main = connect()
        try:
            act = active_version(main)
            prior = _prior_facts(main, act)
            version_no = int(main.execute("SELECT COALESCE(MAX(version_no),0) m FROM dataset_version").fetchone()["m"]) + 1
            vid = new_version_id(main)
        finally:
            main.close()
        fp = _fingerprint(dataset)
        tables["source_snapshot"] = _source_rows(dataset["snapshots"], vid)
        stat_date = dataset["latest_stat_date"]
        current_facts = dict(
            version_id=vid, stat_period=stat_date,
            latest_nav_date=_frame_max_date(tables.get("fact_fund_nav"), "nav_date"),
            latest_snapshot_date=_frame_max_date(tables.get("fact_fund_latest"), "stat_date"),
            latest_issue_start=_frame_max_date(tables.get("fact_issue_market"), "issue_start"),
            latest_establish_date=_frame_max_date(tables.get("fact_issue_market"), "establish_date"),
        )
        changes = _build_changes(prior, current_facts)
        sources = []
        for s in dataset["snapshots"]:
            sources.append(dict(source_id=s["source_id"], url=s.get("url"),
                                fetched_at=s.get("fetched_at"), published_at=s.get("published_at"),
                                content_sha256=s.get("content_sha256"), rows=s.get("rows"),
                                parser_version=s.get("parser_version"), note=s.get("note")))
        meta = dict(version_no=version_no,
                    label=f"真实数据 · {stat_date} · AMAC+东方财富",
                    stat_period=stat_date,
                    created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    raw_hash=fp, status="active" if activate else "archived",
                    sources=sources, notes="AMAC 官方月报（市场级） + 东方财富公开接口（产品级代表性样本）")
        _update_run(run_id, 96, "写入当前数据", f"共 {sum(len(v) for v in tables.values())} 行")
        counts = _write_version(DB_PATH, vid, tables, meta, quality, dataset["stats"],
                                dataset["profile"], is_sample=0, sources=sources,
                                notes=meta["notes"])
        conn = connect()
        try:
            with conn:
                if activate:
                    conn.execute("UPDATE dataset_version SET status='archived' WHERE status='active' AND version_id!=?", (vid,))
                conn.execute("UPDATE ingest_run SET version_id=?,status='success',stage='完成',progress=100,"
                             "finished_at=?,stats_json=?,quality_json=? WHERE run_id=?",
                             (vid, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                              json.dumps(_jsonable(dict(version_id=vid, stat_period=stat_date, rows=counts,
                                              profile=dataset["profile"], stats=dataset["stats"],
                                              changes=changes,
                                              reconciliation=(recon.to_dict(orient="records") if recon is not None else []))),
                                         ensure_ascii=False),
                              json.dumps(quality.summary(), ensure_ascii=False), run_id))
                conn.execute("UPDATE data_source SET status='可用', last_success_at=?, last_attempt_at=? WHERE source_id='AMAC'",
                             (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),) * 2)
                conn.execute("UPDATE data_source SET status='可用', last_success_at=?, last_attempt_at=? WHERE source_id='EASTMONEY'",
                             (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),) * 2)
                conn.execute("UPDATE data_source SET status='采集工具', last_success_at=? WHERE source_id='AKSHARE'",
                             (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),))
            if activate:
                prune_versions(conn, vid)
        finally:
            conn.close()
        _update_run(run_id, 100, "完成", "当前数据已更新，看板已刷新" if activate else "已生成预览（未替换当前数据）")
        return run_id
    except Exception as exc:
        conn = connect()
        with conn:
            conn.execute("UPDATE ingest_run SET status='failed',stage='失败',finished_at=?,log=COALESCE(log,'')||? WHERE run_id=?",
                         (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                          f"\nERROR: {exc}\n{traceback.format_exc()}", run_id))
            conn.execute("UPDATE data_source SET last_attempt_at=? WHERE source_id IN ('AMAC','EASTMONEY')",
                         (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),))
        conn.close()
        raise


def preview_live(limit: int = 0, amac_months: int = 90, force_bulk: bool = False,
                 force_deep: bool = False) -> dict:
    """用本地缓存深度数据快速重算，生成与当前数据的差异预览（不替换）。"""
    init_db()
    if limit <= 0:
        conn0 = connect()
        try:
            act0 = active_version(conn0)
            prof = json.loads(act0["profile_json"] or "{}") if act0 else {}
        except Exception:
            prof = {}
        finally:
            conn0.close()
        limit = int(prof.get("fund_master") or 300)
    dataset = build_dataset(limit=limit, amac_months=amac_months, force_bulk=force_bulk,
                            force_deep=force_deep, skip_deep=not force_deep)
    main = connect()
    try:
        act = active_version(main)
        next_no = int(main.execute("SELECT COALESCE(MAX(version_no),0) m FROM dataset_version").fetchone()["m"]) + 1
    finally:
        main.close()
    tmp = Path(tempfile.mkdtemp(prefix="funddash_live_preview_")) / "preview.db"
    init_db(tmp)
    vid = f"LIVE-PREVIEW-{next_no:03d}"
    tables = dataset["tables"]
    tables["source_snapshot"] = _source_rows(dataset["snapshots"], vid)
    meta = dict(version_no=next_no, label="真实数据预览", stat_period=dataset["latest_stat_date"],
                created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"), raw_hash=_fingerprint(dataset),
                status="preview", sources=[], notes="真实数据预览，未替换当前数据")
    _write_version(tmp, vid, tables, meta, dataset["quality"], dataset["stats"],
                   dataset["profile"], is_sample=0, sources=[], notes="预览")
    diff = {"tables": [], "totals": dict(added=0, updated=0, removed=0, unchanged=0)}
    if act:
        diff = _diff(DB_PATH, act["version_id"], tmp, vid)
    shutil.rmtree(tmp.parent, ignore_errors=True)
    return dict(fingerprint=_fingerprint(dataset), same_as_active=bool(act and act["raw_hash"] == _fingerprint(dataset)),
                stat_period=dataset["latest_stat_date"], active_version=dict(act) if act else None,
                next_version_no=next_no, profile=dataset["profile"],
                row_counts={k: int(len(v)) for k, v in tables.items()},
                clean_stats=dataset["stats"], quality=dataset["quality"].summary(),
                diff=diff, warnings=[], sources=dataset["snapshots"])
