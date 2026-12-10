"""数据管道执行器：一键更新 / 更新预览 / 版本化落库。

流程（对应 PRD 4.5 的数据工作流）：
  原始数据 -> 校验清洗 -> 指标计算 -> 版本快照 -> 更新预览 -> 原子切换
"""
from __future__ import annotations

import json
import shutil
import tempfile
import traceback
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from app.config import DB_PATH, PROCESSED_DIR, SAMPLE_TAG
from app.database import active_version, activate, connect, init_db, new_version_id, prune_versions, resolve_version
from app.pipeline import etl, metrics, sample_generator

DIFF_KEYS = {
    "fact_market_monthly": (["stat_date", "category_code"], ["aum_yi", "fund_count"]),
    "fact_market_total_monthly": (["stat_date"], ["aum_yi", "fund_count"]),
    "fact_fund_monthly": (["stat_date", "share_id"], ["aum_yi", "shares_yi", "nav"]),
    "fact_fund_nav": (["share_id", "nav_date"], ["nav_accum"]),
    "fact_fund_perf": (["stat_date", "share_id"], ["ret_1y", "peer_rank"]),
    "fact_manager_rank": (["stat_date", "manager_id"], ["aum_yi", "rank"]),
    "fact_issue": (["issue_id"], ["raised_amount_yi", "status"]),
    "dim_fund": (["fund_id"], ["category_code", "manager_id"]),
    "dim_share_class": (["share_id"], ["mgmt_fee", "share_class"]),
}

TABLE_LABEL = {
    "fact_market_monthly": "市场分类月度统计",
    "fact_market_total_monthly": "市场总量月度统计",
    "fact_fund_monthly": "基金份额月度规模",
    "fact_fund_nav": "基金净值序列",
    "fact_fund_perf": "基金区间业绩指标",
    "fact_manager_rank": "管理人排名",
    "fact_issue": "发行/成立记录",
    "dim_fund": "基金主产品维度",
    "dim_share_class": "份额类别维度",
    "dim_manager": "管理人维度",
    "fact_category_contribution": "规模增长贡献",
    "fact_manager_category_mix": "管理人类型布局",
}


def _log_updater(run_id: str, progress: int, stage: str, log: str, path: Path | None = None) -> None:
    conn = connect(path)
    try:
        with conn:
            conn.execute("UPDATE ingest_run SET progress=?, stage=?, log=COALESCE(log,'')||? WHERE run_id=?",
                         (progress, stage, f"[{datetime.now():%H:%M:%S}] {log}\n", run_id))
    finally:
        conn.close()


def _prepare_inputs() -> tuple[dict, dict, dict, object, dict, str]:
    files = etl.list_raw_files()
    if not files:
        raise RuntimeError("未找到原始数据文件，请先执行 scripts/gen_sample_data.py 或上传数据文件")
    fingerprint = etl.raw_fingerprint(files)
    frames = etl.load_raw(files)
    clean, quality, clean_stats = etl.clean(frames)
    if clean["market_monthly"].empty:
        raise RuntimeError("清洗后市场月度统计为空，无法计算指标")
    stat_date = clean["market_monthly"]["stat_date"].max().strftime("%Y-%m-%d")
    return files, frames, clean, quality, clean_stats, stat_date


def _write_version(db_path: Path, version_id: str, tables: dict[str, pd.DataFrame],
                   meta: dict, quality, stats: dict, profile: dict,
                   is_sample: int = 1, sources: list[dict] | None = None,
                   notes: str | None = None) -> dict:
    conn = connect(db_path)
    try:
        for name, df in tables.items():
            if df is None or len(df) == 0:
                continue
            allowed = [c["name"] for c in conn.execute(f"PRAGMA table_info({name})")]
            out = df[[c for c in df.columns if c in allowed]].copy()
            if "version_id" in allowed:
                out.insert(0, "version_id", version_id)
            # SQLite 默认单条语句最多 32766 个绑定变量；按列宽动态取块，避免宽表 chunksize=5000 超限。
            chunk = max(1, min(5000, 30000 // max(1, len(out.columns))))
            out.to_sql(name, conn, if_exists="append", index=False, chunksize=chunk, method="multi")
        cat = etl.category_dim()
        cat.insert(0, "version_id", version_id)
        cat.to_sql("dim_category", conn, if_exists="append", index=False)
        qdf = quality.to_frame()
        if not qdf.empty:
            qdf.insert(0, "version_id", version_id)
            qdf.to_sql("data_quality_issue", conn, if_exists="append", index=False)
        with conn:
            conn.execute(
                "INSERT INTO dataset_version(version_id,version_no,label,stat_period,created_at,raw_hash,"
                "status,source_summary,quality_json,is_sample,profile_json,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (version_id, meta["version_no"], meta["label"], meta["stat_period"], meta["created_at"],
                 meta["raw_hash"], meta["status"],
                 json.dumps(sources if sources is not None else meta["sources"], ensure_ascii=False),
                 json.dumps(quality.summary(), ensure_ascii=False), is_sample,
                 json.dumps(profile or {}, ensure_ascii=False),
                 notes or meta.get("notes", SAMPLE_TAG)))
        conn.commit()
    finally:
        conn.close()
    return {name: int(len(df)) for name, df in tables.items() if df is not None and len(df) > 0}


def _diff(old_db: Path, old_version: str, new_db: Path, new_version: str) -> dict:
    """逐表比较新增/更新/删除，形成“更新预览”。"""
    o = connect(old_db)
    n = connect(new_db)
    rows = []
    tot = dict(added=0, updated=0, removed=0, unchanged=0)
    try:
        for table, (keys, vals) in DIFF_KEYS.items():
            try:
                old = pd.read_sql(f"SELECT {','.join(keys + vals)} FROM {table} WHERE version_id=?",
                                  o, params=(old_version,))
                new = pd.read_sql(f"SELECT {','.join(keys + vals)} FROM {table} WHERE version_id=?",
                                  n, params=(new_version,))
            except Exception:
                continue
            if old.empty and new.empty:
                continue
            old_key = old[keys].astype(str).agg("|".join, axis=1) if not old.empty else pd.Series(dtype=str)
            new_key = new[keys].astype(str).agg("|".join, axis=1) if not new.empty else pd.Series(dtype=str)
            added = int((~new_key.isin(set(old_key))).sum())
            removed = int((~old_key.isin(set(new_key))).sum())
            common = new_key[new_key.isin(set(old_key))]
            updated = 0
            if len(common):
                m = new.assign(_k=new_key).merge(old.assign(_k=old_key), on="_k", suffixes=("_new", "_old"))
                for v in vals:
                    a, b = m[f"{v}_new"], m[f"{v}_old"]
                    if a.dtype.kind in "if" and b.dtype.kind in "if":
                        # 空值视为“未变化”，否则 NaN != NaN 会被误计为更新
                        updated += int((~np.isclose(a.astype(float), b.astype(float),
                                                    atol=1e-6, equal_nan=True)).sum())
                    else:
                        updated += int((a.fillna("").astype(str) != b.fillna("").astype(str)).sum())
                updated = min(updated, len(common))
            unchanged = max(len(new) - added - updated, 0)
            rows.append(dict(table=table, label=TABLE_LABEL.get(table, table), old_rows=len(old),
                             new_rows=len(new), added=added, updated=updated, removed=removed,
                             unchanged=unchanged))
            tot["added"] += added
            tot["updated"] += updated
            tot["removed"] += removed
            tot["unchanged"] += unchanged
    finally:
        o.close()
        n.close()
    return dict(tables=rows, totals=tot)


def preview_update() -> dict:
    """在临时库中完整重算一遍，与当前生效版本比较，产出更新预览（不落正式库）。"""
    init_db()
    files, frames, clean, quality, clean_stats, stat_date = _prepare_inputs()
    fingerprint = etl.raw_fingerprint(files)
    tables = metrics.build_all(clean, stat_date)
    profile = etl.dataset_profile(clean)

    main = connect()
    try:
        act = active_version(main)
        next_no = int(main.execute("SELECT COALESCE(MAX(version_no),0) m FROM dataset_version").fetchone()["m"]) + 1
    finally:
        main.close()

    tmp_db = Path(tempfile.mkdtemp(prefix="funddash_preview_")) / "preview.db"
    init_db(tmp_db)
    vid = f"PREVIEW-{next_no:03d}"
    meta = dict(version_no=next_no, label="预览数据", stat_period=stat_date,
                created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"), raw_hash=fingerprint,
                status="preview", sources=_source_summary(files), notes="预览，未生效")
    _write_version(tmp_db, vid, tables, meta, quality, clean_stats, profile)

    diff = {"tables": [], "totals": dict(added=0, updated=0, removed=0, unchanged=0)}
    if act:
        diff = _diff(DB_PATH, act["version_id"], tmp_db, vid)
    shutil.rmtree(tmp_db.parent, ignore_errors=True)

    warnings = []
    if diff["totals"]["removed"] > 0:
        warnings.append(f"本次更新将移除 {diff['totals']['removed']} 条记录，请确认是否为源数据缺失导致")
    if quality.summary()["error"] > 0:
        warnings.append(f"存在 {quality.summary()['error']} 类错误级质量问题，建议先修正源数据")
    if act and act["stat_period"] and stat_date < act["stat_period"]:
        warnings.append("新数据集统计期末早于当前生效版本，可能是历史回补，需确认覆盖顺序")

    return dict(
        fingerprint=fingerprint,
        same_as_active=bool(act and act["raw_hash"] == fingerprint),
        stat_period=stat_date,
        active_version=dict(act) if act else None,
        next_version_no=next_no,
        profile=profile,
        row_counts={k: int(len(v)) for k, v in tables.items()},
        clean_stats=clean_stats,
        quality=quality.summary(),
        diff=diff,
        warnings=warnings,
        sources=_source_summary(files),
    )


def _source_summary(files: dict[str, list[dict]]) -> list[dict]:
    out = []
    for table, items in files.items():
        for it in items:
            out.append(dict(table=table, table_label=etl.TABLES.get(table, table),
                            file=it["path"].name, layer=it["layer"],
                            rows=int(it["path"].read_text(encoding="utf-8").count("\n")) - 1))
    return out


def run_update(mode: str = "full", trigger: str = "manual", activate: bool = True) -> str:
    """同步执行一次一键更新，返回 run_id。API 会把该函数放入后台线程。"""
    init_db()
    conn = connect()
    run_id = f"R{datetime.now().strftime('%Y%m%d%H%M%S')}"
    with conn:
        conn.execute("INSERT INTO ingest_run(run_id,mode,trigger,started_at,status,stage,progress,log) "
                     "VALUES(?,?,?,?,?,?,?,?)",
                     (run_id, mode, trigger, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                      "running", "初始化", 2, ""))
        conn.execute("UPDATE data_source SET last_success_at=? WHERE source_id IN ('AMAC','EASTMONEY')",
                     (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),))
    conn.close()

    try:
        _log_updater(run_id, 8, "读取原始数据", "扫描 data/raw 与 data/raw/incoming")
        files = etl.list_raw_files()
        fingerprint = etl.raw_fingerprint(files)
        _log_updater(run_id, 15, "校验与清洗", "执行字段/日期/重复/缺失/异常/参照完整性校验")
        frames = etl.load_raw(files)
        clean, quality, clean_stats = etl.clean(frames)
        if clean["market_monthly"].empty:
            raise RuntimeError("清洗后市场统计为空")
        stat_date = clean["market_monthly"]["stat_date"].max().strftime("%Y-%m-%d")
        profile = etl.dataset_profile(clean)
        _log_updater(run_id, 40, "指标计算", "市场规模、结构、管理人排名、区间业绩、贡献率")

        main = connect()
        try:
            act = active_version(main)
            if act and act["raw_hash"] == fingerprint and mode != "force":
                summary = dict(skipped=True, reason="输入数据指纹未变化", active=act["version_id"])
                with main:
                    main.execute("UPDATE ingest_run SET status='success',stage='完成（幂等跳过）',progress=100,"
                                 "finished_at=?,stats_json=?,quality_json=? WHERE run_id=?",
                                 (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                  json.dumps(summary, ensure_ascii=False),
                                  json.dumps(quality.summary(), ensure_ascii=False), run_id))
                _log_updater(run_id, 100, "完成（幂等跳过）", "原始数据未变化，未重复写入")
                return run_id
            version_no = int(main.execute("SELECT COALESCE(MAX(version_no),0) m FROM dataset_version").fetchone()["m"]) + 1
            vid = new_version_id(main)
        finally:
            main.close()

        tables = metrics.build_all(clean, stat_date)
        _log_updater(run_id, 65, "指标计算", f"生成 {sum(len(v) for v in tables.values())} 条指标记录")
        _log_updater(run_id, 80, "写入当前数据", "写入当前数据集")
        meta = dict(version_no=version_no, label=f"样例数据 · {stat_date}",
                    stat_period=stat_date, created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    raw_hash=fingerprint, status="active" if activate else "archived", sources=_source_summary(files),
                    notes=f"{SAMPLE_TAG}｜统计期末 {stat_date}｜原始文件 {len(files)} 组")
        counts = _write_version(DB_PATH, vid, tables, meta, quality, clean_stats, profile)
        main = connect()
        try:
            with main:
                if activate:
                    main.execute("UPDATE dataset_version SET status='archived' WHERE status='active' AND version_id!=?", (vid,))
                main.execute("UPDATE ingest_run SET version_id=?,status='success',stage='完成',progress=100,finished_at=?,"
                             "stats_json=?,quality_json=? WHERE run_id=?",
                             (vid, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                              json.dumps(dict(version_id=vid, stat_period=stat_date, rows=counts,
                                              clean_stats=clean_stats, profile=profile), ensure_ascii=False),
                              json.dumps(quality.summary(), ensure_ascii=False), run_id))
            if activate:
                prune_versions(main, vid)
        finally:
            main.close()
        _log_updater(run_id, 100, "完成", "当前数据已更新，看板已刷新，无需逐张修改图表" if activate else "已生成预览（未替换当前数据）")
        return run_id
    except Exception as exc:
        conn = connect()
        with conn:
            conn.execute("UPDATE ingest_run SET status='failed',stage='失败',finished_at=?,log=COALESCE(log,'')||? WHERE run_id=?",
                         (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), f"\nERROR: {exc}\n{traceback.format_exc()}", run_id))
        conn.close()
        raise


def run_preview_task() -> str:
    """预览任务：写入 ingest_run，便于数据中心展示历史。"""
    init_db()
    conn = connect()
    run_id = f"P{datetime.now().strftime('%Y%m%d%H%M%S')}"
    with conn:
        conn.execute("INSERT INTO ingest_run(run_id,mode,trigger,started_at,status,stage,progress,log) "
                     "VALUES(?,?,?,?,?,?,?,?)",
                     (run_id, "preview", "manual", datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                      "running", "预演", 10, ""))
    conn.close()
    try:
        pv = preview_update()
        conn = connect()
        with conn:
            conn.execute("UPDATE ingest_run SET status='preview_ready',stage='预览就绪',progress=100,finished_at=?,"
                         "preview_json=?,quality_json=? WHERE run_id=?",
                         (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                          json.dumps(pv, ensure_ascii=False),
                          json.dumps(pv["quality"], ensure_ascii=False), run_id))
        conn.close()
    except Exception as exc:
        conn = connect()
        with conn:
            conn.execute("UPDATE ingest_run SET status='failed',stage='失败',finished_at=?,log=? WHERE run_id=?",
                         (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), str(exc), run_id))
        conn.close()
        raise
    return run_id
