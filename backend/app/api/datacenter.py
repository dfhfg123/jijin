"""数据中心：数据源、版本、质量、一键更新与更新预览。"""
from __future__ import annotations

import json
import math
import shutil
import sqlite3
import threading
from datetime import date, datetime
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile

from app.config import DB_PATH, INCOMING_DIR, RAW_DIR, SAMPLE_TAG
from app.database import active_version, connect, delete_version
from app.pipeline import etl, runner
from app.services import demo_replay

router = APIRouter(prefix="/api/data", tags=["data"])


def db():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def _jsonable(obj):
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    return obj


def _bg(fn, *args, **kwargs):
    t = threading.Thread(target=fn, args=args, kwargs=kwargs, daemon=True)
    t.start()
    return t


# 数据新鲜度 / 覆盖 SLA 阈值：集中在此，便于后续按运营口径调整
FRESHNESS_THRESHOLDS = {
    "amac_market": {"warn_days": 120, "error_days": 180},
    "product_scale": {"warn_days": 180, "error_days": 240},
    "nav_snapshot": {"warn_days": 10, "error_days": 30},
    "sample_coverage": {"warn_pct": 5.0, "error_pct": 2.0},
    "manager_coverage": {"warn_pct": 95.0, "error_pct": 80.0},
    "ingest_run": {"warn_hours": 48, "error_hours": 168},
}


def _parse_date(value) -> date | None:
    """把 YYYY-MM-DD（或带时间的字符串）解析为日期；失败返回 None。"""
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _parse_ts(value) -> datetime | None:
    """解析采集时间戳，兼容空格/T 分隔与缺少秒的写法。"""
    if not value:
        return None
    s = str(value).replace("T", " ")[:19]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _latest_value(conn: sqlite3.Connection, table: str, column: str, version_id: str | None):
    """读取某版本下某表的最大日期/时间；表不存在或无版本返回 None。"""
    if not version_id or not _has_table(conn, table):
        return None
    row = conn.execute(f"SELECT MAX({column}) AS v FROM {table} WHERE version_id=?", (version_id,)).fetchone()
    return row["v"] if row else None


def _age_status(age: int | None, warn: int, error: int) -> str:
    """日期滞后判定：取不到日期按需关注，超过阈值按异常。"""
    if age is None:
        return "warn"
    if age > error:
        return "error"
    if age > warn:
        return "warn"
    return "ok"


def _pct_status(pct: float | None, warn: float, error: float) -> str:
    """覆盖率判定：取不到按需关注，低于阈值按异常。"""
    if pct is None:
        return "warn"
    if pct < error:
        return "error"
    if pct < warn:
        return "warn"
    return "ok"


def _check(key: str, label: str, value, display: str, age_days, threshold: str,
           status: str, note: str, **extra) -> dict:
    item = dict(key=key, label=label, value=value, display=display, age_days=age_days,
                threshold=threshold, status=status, note=note)
    item.update(extra)
    return item


@router.get("/sources")
def sources(conn: sqlite3.Connection = Depends(db)):
    items = [dict(r) for r in conn.execute("SELECT * FROM data_source")]
    files = etl.list_raw_files()
    for it in items:
        it["raw_files"] = [dict(file=f["path"].name, layer=f["layer"],
                                size_kb=round(f["path"].stat().st_size / 1024, 1))
                           for f in files.get("market_monthly", [])] if it["source_id"] in ("AMAC", "MANUAL") else \
            [dict(file=f["path"].name, layer=f["layer"], size_kb=round(f["path"].stat().st_size / 1024, 1))
             for tbl in files for f in files[tbl]][:8] if it["source_id"] == "EASTMONEY" else []
    act = active_version(conn)
    live = bool(act and not act["is_sample"])
    return dict(items=items,
                is_sample=False if live else True,
                incoming_dir=str(INCOMING_DIR),
                layers=[
                    dict(name="原始层", desc="data/raw 与 data/raw/incoming 中的 CSV，保持源字段不动"),
                    dict(name="清洗层", desc="校验、去重、分类归一、参照完整性检查"),
                    dict(name="指标层", desc="市场规模/结构/排名/业绩/资金流等派生指标"),
                    dict(name="服务层", desc="只读查询，不影响原始数据"),
                ],
                disclaimer=("市场级来自 AMAC 官方月报；产品级来自东方财富公开接口的代表性样本，"
                            "样本加总不等于行业总规模。") if live else f"当前全部数据为{SAMPLE_TAG}，不代表真实市场。")


@router.get("/versions")
def versions(conn: sqlite3.Connection = Depends(db)):
    items = []
    for r in conn.execute("SELECT * FROM dataset_version ORDER BY version_no DESC"):
        d = dict(r)
        d["quality"] = json.loads(d.pop("quality_json") or "{}")
        d["sources"] = json.loads(d.pop("source_summary") or "[]")
        d["profile"] = json.loads(d.pop("profile_json") or "{}")
        d["is_active"] = d["status"] == "active"
        items.append(d)
    return dict(items=items)


@router.get("/quality")
def quality(version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    act = active_version(conn)
    v = version or (act["version_id"] if act else None)
    if not v:
        raise HTTPException(404, "无可用数据版本")
    issues = [dict(r) for r in conn.execute("SELECT * FROM data_quality_issue WHERE version_id=?", (v,))]
    ver = conn.execute("SELECT * FROM dataset_version WHERE version_id=?", (v,)).fetchone()
    recon = [dict(r) for r in conn.execute(
        "SELECT * FROM reconciliation_result WHERE version_id=?", (v,))] if _has_table(conn, "reconciliation_result") else []
    checks = [
        dict(code="FIELD_SCHEMA", name="字段完整性", desc="必需字段是否齐全", status="pass" if not any(
            i["rule_code"].startswith("MISSING_COLUMN") for i in issues) else "fail"),
        dict(code="DATE_PARSE", name="日期可解析性", desc="日期格式归一（支持 2026/09/30）", status="pass" if not any(
            i["rule_code"].startswith("BAD_DATE") for i in issues) else "warn"),
        dict(code="DEDUP", name="重复记录", desc="业务主键去重（后到覆盖先到）", status="warn" if any(
            i["rule_code"].startswith("DUPLICATE") for i in issues) else "pass"),
        dict(code="RANGE", name="数值合理性", desc="规模/净值必须为正", status="fail" if any(
            i["rule_code"].startswith("INVALID") and i["severity"] == "error" for i in issues) else "pass"),
        dict(code="REF", name="参照完整性", desc="份额/规模记录必须能关联到主产品", status="pass" if not any(
            i["rule_code"].startswith("ORPHAN") for i in issues) else "fail"),
        dict(code="MAP", name="分类归一", desc="别名/未知分类映射到一级分类", status="warn" if any(
            i["rule_code"].startswith("CATEGORY") for i in issues) else "pass"),
        dict(code="OFFICIAL_RECONCILE", name="官方口径对账", desc="六分类加总 / 跟踪样本 / 规模正数",
             status="fail" if any(x["status"] == "fail" for x in recon)
             else ("warn" if any(x["status"] == "warn" for x in recon) else "pass")),
    ]
    tables = []
    for t in ("fact_market_monthly", "fact_market_total_monthly", "fact_fund_monthly", "fact_fund_nav",
              "fact_fund_perf", "fact_manager_rank", "fact_issue", "dim_fund", "dim_share_class",
              "fact_fund_latest", "coverage_stat", "reconciliation_result", "fact_market_legacy_monthly"):
        if _has_table(conn, t):
            tables.append(dict(table=t, rows=conn.execute(f"SELECT COUNT(*) c FROM {t} WHERE version_id=?", (v,)).fetchone()["c"]))
    return dict(version_id=v, version_label=ver["label"] if ver else None,
                is_sample=bool(ver["is_sample"]) if ver else None,
                quality=json.loads(ver["quality_json"] or "{}") if ver else {},
                issues=issues, checks=checks, tables=tables, reconciliation=recon,
                note="错误级问题会导致对应记录被剔除并在此标记；看板中相关指标会显示为空而非 0。")


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


@router.get("/runs")
def runs(limit: int = 20, conn: sqlite3.Connection = Depends(db)):
    items = []
    for r in conn.execute("SELECT * FROM ingest_run ORDER BY started_at DESC LIMIT ?", (limit,)):
        d = dict(r)
        d["stats"] = _jsonable(json.loads(d.pop("stats_json") or "{}"))
        d["quality"] = _jsonable(json.loads(d.pop("quality_json") or "{}"))
        d["preview"] = _jsonable(json.loads(d.pop("preview_json") or "{}")) if d.get("preview_json") else None
        items.append(d)
    return dict(items=items)


@router.get("/runs/{run_id}")
def run_detail(run_id: str, conn: sqlite3.Connection = Depends(db)):
    r = conn.execute("SELECT * FROM ingest_run WHERE run_id=?", (run_id,)).fetchone()
    if not r:
        raise HTTPException(404, "任务不存在")
    d = dict(r)
    d["stats"] = _jsonable(json.loads(d.pop("stats_json") or "{}"))
    d["quality"] = _jsonable(json.loads(d.pop("quality_json") or "{}"))
    d["preview"] = _jsonable(json.loads(d.pop("preview_json") or "{}")) if d.get("preview_json") else None
    return d


@router.post("/update/preview")
def preview():
    rid = f"P{datetime.now().strftime('%Y%m%d%H%M%S')}"
    _bg(runner.run_preview_task)
    return dict(run_id=rid, status="running",
                message="已在后台启动更新预览：将完整重算并与当前数据比对，不改动线上数据。")


@router.post("/update")
def update(mode: str = "incremental", trigger: str = "manual", payload: dict | None = Body(None)):
    mode = (payload or {}).get("mode") or mode
    if mode not in ("incremental", "force", "full"):
        raise HTTPException(400, "mode 仅支持 incremental / force / full")
    rid = f"R{datetime.now().strftime('%Y%m%d%H%M%S')}"
    _bg(runner.run_update, mode, trigger)
    return dict(run_id=rid, status="running",
                message=("已开始强制重算（忽略原始指纹）：读取 → 校验 → 指标 → 替换当前数据 → 刷新看板。"
                         if mode != "incremental" else
                         "已开始一键更新：读取原始数据 → 校验清洗 → 指标计算 → 更新当前数据集 → 刷新看板。"))


@router.post("/activate")
def activate_version(version_id: str, conn: sqlite3.Connection = Depends(db)):
    r = conn.execute("SELECT * FROM dataset_version WHERE version_id=?", (version_id,)).fetchone()
    if not r:
        raise HTTPException(404, "版本不存在")
    with conn:
        conn.execute("UPDATE dataset_version SET status='archived' WHERE status='active'")
        conn.execute("UPDATE dataset_version SET status='active' WHERE version_id=?", (version_id,))
    return dict(ok=True, active=version_id,
                message="已更新当前数据集，所有看板将重新读取指标。")


@router.delete("/versions/{version_id}")
def remove_version(version_id: str, conn: sqlite3.Connection = Depends(db)):
    r = conn.execute("SELECT status FROM dataset_version WHERE version_id=?", (version_id,)).fetchone()
    if not r:
        raise HTTPException(404, "版本不存在")
    if r["status"] == "active":
        raise HTTPException(400, "生效版本不可删除，请先切换到其他版本")
    delete_version(conn, version_id)
    return dict(ok=True)


@router.post("/import")
async def import_file(file: UploadFile = File(...)):
    name = Path(file.filename or "upload.csv").name
    allowed = tuple(etl.TABLES)
    if not name.endswith((".csv", ".xlsx")):
        raise HTTPException(400, "仅支持 CSV / XLSX")
    table = next((t for t in allowed if name.startswith(t)), None)
    if not table:
        raise HTTPException(400, f"文件名需以表名开头：{', '.join(allowed)}")
    INCOMING_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    target = INCOMING_DIR / f"{table}_{ts}_{name}"
    target.write_bytes(await file.read())
    if name.endswith(".xlsx"):
        import pandas as pd
        df = pd.read_excel(target, dtype=str)
        df.to_csv(target.with_suffix(".csv"), index=False, encoding="utf-8")
        target.unlink()
        target = target.with_suffix(".csv")
    return dict(ok=True, table=table, saved=str(target),
                message="文件已进入增量层 data/raw/incoming。请先执行“预览更新”核对差异，再一键更新。")


@router.get("/raw-files")
def raw_files():
    files = etl.list_raw_files()
    out = []
    for tbl, items in files.items():
        for it in items:
            out.append(dict(table=tbl, table_label=etl.TABLES.get(tbl, tbl), file=it["path"].name,
                            layer=it["layer"], path=str(it["path"]),
                            size_kb=round(it["path"].stat().st_size / 1024, 1),
                            modified=datetime.fromtimestamp(it["path"].stat().st_mtime).strftime("%Y-%m-%d %H:%M")))
    return dict(items=out, raw_dir=str(RAW_DIR), incoming_dir=str(INCOMING_DIR))


@router.get("/profile")
def profile(conn: sqlite3.Connection = Depends(db)):
    act = active_version(conn)
    if not act:
        raise HTTPException(404, "无可用数据版本")
    return dict(profile=json.loads(act["profile_json"] or "{}"),
                sources=json.loads(act["source_summary"] or "[]"),
                is_sample=bool(act["is_sample"]), version=act["version_id"])


@router.get("/coverage")
def coverage(version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    act = active_version(conn)
    v = version or (act["version_id"] if act else None)
    if not v or not _has_table(conn, "coverage_stat"):
        return dict(items=[], note="当前数据无覆盖率统计")
    items = [dict(r) for r in conn.execute(
        "SELECT * FROM coverage_stat WHERE version_id=? ORDER BY CASE scope WHEN 'total' THEN 0 "
        "WHEN 'category' THEN 1 ELSE 2 END, official_aum_yi DESC", (v,))]
    for it in items:
        if it.get("coverage_pct") is None and it.get("official_count"):
            it["coverage_pct"] = round(it["tracked_count"] / it["official_count"] * 100, 2)
            it["coverage_basis"] = "count"
        elif it.get("coverage_pct") is not None:
            it.setdefault("coverage_basis", "aum" if it.get("official_aum_yi") else "count")
    return dict(version_id=v, items=items,
                note="市场级为 AMAC 官方口径；tracked 为东方财富公开接口的代表性样本，覆盖率用于说明样本代表性，不代表全量。")


@router.get("/freshness")
def freshness(conn: sqlite3.Connection = Depends(db)):
    """数据新鲜度与覆盖 SLA：只读现有表，按系统当前日期计算滞后，不写任何数据。"""
    now = datetime.now()
    act = active_version(conn)
    vid = act["version_id"] if act else None
    version = dict(version_id=act["version_id"], version_no=act["version_no"], label=act["label"],
                   stat_period=act["stat_period"], created_at=act["created_at"], status=act["status"]) if act else None
    checks: list[dict] = []

    # 1) AMAC 官方市场月报最新期
    amac_date = _latest_value(conn, "fact_market_monthly", "stat_date", vid) \
        or _latest_value(conn, "fact_market_total_monthly", "stat_date", vid)
    amac_age = (now.date() - _parse_date(amac_date)).days if _parse_date(amac_date) else None
    th = FRESHNESS_THRESHOLDS["amac_market"]
    checks.append(_check(
        "amac_market", "AMAC 市场月报", amac_date, str(amac_date or "未找到"), amac_age,
        f"≤ {th['warn_days']} 天（> {th['error_days']} 天异常）",
        _age_status(amac_age, th["warn_days"], th["error_days"]),
        "中基协官方月度行业统计，最新一期期末日期"))

    # 2) 产品规模最新季度
    scale_date = _latest_value(conn, "fact_fund_monthly", "stat_date", vid)
    scale_age = (now.date() - _parse_date(scale_date)).days if _parse_date(scale_date) else None
    th = FRESHNESS_THRESHOLDS["product_scale"]
    checks.append(_check(
        "product_scale", "产品规模最新期", scale_date, str(scale_date or "未找到"), scale_age,
        f"≤ {th['warn_days']} 天（> {th['error_days']} 天异常）",
        _age_status(scale_age, th["warn_days"], th["error_days"]),
        "东财规模为季度披露，非月度；滞后按季度频率判定"))

    # 3) 产品净值最新日期（优先历史净值表，缺失时回退最新快照）
    nav_date = _latest_value(conn, "fact_fund_nav", "nav_date", vid) \
        or _latest_value(conn, "fact_fund_latest", "stat_date", vid)
    nav_age = (now.date() - _parse_date(nav_date)).days if _parse_date(nav_date) else None
    th = FRESHNESS_THRESHOLDS["nav_snapshot"]
    checks.append(_check(
        "nav_snapshot", "产品净值最新日", nav_date, str(nav_date or "未找到"), nav_age,
        f"≤ {th['warn_days']} 天（> {th['error_days']} 天异常）",
        _age_status(nav_age, th["warn_days"], th["error_days"]),
        "历史净值 + 最新快照的最大估值日"))

    # 4) 样本规模覆盖率
    total_cov = None
    if vid and _has_table(conn, "coverage_stat"):
        total_cov = conn.execute(
            "SELECT * FROM coverage_stat WHERE version_id=? AND scope='total' ORDER BY stat_date DESC LIMIT 1",
            (vid,)).fetchone()
    cov_pct = None
    if total_cov:
        cov_pct = total_cov["coverage_pct"]
        if cov_pct is None and total_cov["official_aum_yi"]:
            cov_pct = round(total_cov["tracked_aum_yi"] / total_cov["official_aum_yi"] * 100, 2)
    th = FRESHNESS_THRESHOLDS["sample_coverage"]
    checks.append(_check(
        "sample_coverage", "样本规模覆盖率", cov_pct,
        f"{cov_pct:.2f}%" if cov_pct is not None else "未找到", None,
        f"≥ {th['warn_pct']:.0f}%（< {th['error_pct']:.0f}% 异常）",
        _pct_status(cov_pct, th["warn_pct"], th["error_pct"]),
        (f"样本 {int(total_cov['tracked_count'])} 只 / 官方 {int(total_cov['official_count'])} 只"
         if total_cov else "当前数据无覆盖率统计"),
        coverage_pct=round(cov_pct, 2) if cov_pct is not None else None))

    # 5) 管理人覆盖率（家数口径）
    mgr_cov = None
    if vid and _has_table(conn, "coverage_stat"):
        mgr_cov = conn.execute(
            "SELECT * FROM coverage_stat WHERE version_id=? AND scope='manager' ORDER BY stat_date DESC LIMIT 1",
            (vid,)).fetchone()
    mgr_pct = None
    if mgr_cov:
        mgr_pct = mgr_cov["coverage_pct"]
        if mgr_pct is None and mgr_cov["official_count"]:
            mgr_pct = round(mgr_cov["tracked_count"] / mgr_cov["official_count"] * 100, 2)
    th = FRESHNESS_THRESHOLDS["manager_coverage"]
    checks.append(_check(
        "manager_coverage", "管理人覆盖率", mgr_pct,
        (f"{mgr_pct:.2f}%（{int(mgr_cov['tracked_count'])}/{int(mgr_cov['official_count'])} 家）"
         if mgr_pct is not None and mgr_cov else "未找到"), None,
        f"≥ {th['warn_pct']:.0f}%（< {th['error_pct']:.0f}% 异常）",
        _pct_status(mgr_pct, th["warn_pct"], th["error_pct"]),
        "已跟踪管理人家数 / AMAC 官方管理人家数",
        coverage_pct=round(mgr_pct, 2) if mgr_pct is not None else None))

    # 6) 当前版本质量问题：error 才算异常，warn 仅提示
    quality = json.loads(act["quality_json"] or "{}") if act else {}
    q_err = int(quality.get("error") or 0)
    q_warn = int(quality.get("warn") or 0)
    q_info = int(quality.get("info") or 0)
    q_status = "error" if q_err > 0 else ("warn" if q_warn > 0 else "ok")
    checks.append(_check(
        "quality", "当前数据质量问题", q_err,
        f"{q_err} 错误 / {q_warn} 警告 / {q_info} 提示", None, "错误 = 0 项", q_status,
        "警告与提示保留标注，不升级为 SLA 异常"))

    # 7) 官方口径对账
    recon_rows = []
    if vid and _has_table(conn, "reconciliation_result"):
        recon_rows = [dict(r) for r in conn.execute(
            "SELECT status FROM reconciliation_result WHERE version_id=?", (vid,))]
    pass_n = sum(1 for r in recon_rows if r["status"] == "pass")
    fail_n = sum(1 for r in recon_rows if r["status"] == "fail")
    warn_n = len(recon_rows) - pass_n - fail_n
    if not recon_rows:
        recon_status = "warn"
    elif fail_n:
        recon_status = "error"
    elif warn_n:
        recon_status = "warn"
    else:
        recon_status = "ok"
    checks.append(_check(
        "reconciliation", "官方口径对账", f"{pass_n}/{len(recon_rows)} pass",
        f"{pass_n}/{len(recon_rows)} 通过" if recon_rows else "未找到", None, "全部 pass",
        recon_status, "六分类加总 / 样本不超官方 / 规模正数",
        pass_count=pass_n, warn_count=warn_n, fail_count=fail_n))

    # 8) 最近一次成功采集
    last_run = conn.execute(
        "SELECT run_id, started_at, finished_at FROM ingest_run WHERE status='success' "
        "ORDER BY COALESCE(finished_at, started_at) DESC LIMIT 1").fetchone()
    run_ts = (last_run["finished_at"] or last_run["started_at"]) if last_run else None
    run_dt = _parse_ts(run_ts)
    run_hours = round((now - run_dt).total_seconds() / 3600, 1) if run_dt else None
    th = FRESHNESS_THRESHOLDS["ingest_run"]
    run_status = _age_status(
        None if run_hours is None else int(run_hours),
        th["warn_hours"], th["error_hours"]) if run_hours is not None else "warn"
    checks.append(_check(
        "ingest_run", "最近成功采集", run_ts, f"{run_ts}（{run_hours:.1f} 小时前）" if run_hours is not None else "未找到",
        round(run_hours / 24) if run_hours is not None else None,
        f"≤ {th['warn_hours']} 小时（> {th['error_hours']} 小时异常）", run_status,
        "ingest_run 中 status='success' 的最新记录",
        age_hours=run_hours, run_id=last_run["run_id"] if last_run else None))

    summary = dict(
        ok=sum(1 for c in checks if c["status"] == "ok"),
        warn=sum(1 for c in checks if c["status"] == "warn"),
        error=sum(1 for c in checks if c["status"] == "error"))
    overall = "error" if summary["error"] else ("warn" if summary["warn"] else "ok")
    return _jsonable(dict(
        as_of=now.strftime("%Y-%m-%d %H:%M:%S"), version=version,
        is_sample=bool(act["is_sample"]) if act else True,
        overall=overall, summary=summary, checks=checks,
        thresholds=FRESHNESS_THRESHOLDS,
        note="只读校验，不写任何表；按系统当前日期计算滞后天数。取不到数据时按需关注或异常处理。"))


@router.get("/reconciliation")
def reconciliation(version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    act = active_version(conn)
    v = version or (act["version_id"] if act else None)
    if not v or not _has_table(conn, "reconciliation_result"):
        return dict(items=[], note="当前数据无对账结果")
    return dict(version_id=v, items=[dict(r) for r in conn.execute(
        "SELECT * FROM reconciliation_result WHERE version_id=?", (v,))])


@router.get("/legacy")
def legacy(version: str | None = None, limit: int = 24, conn: sqlite3.Connection = Depends(db)):
    act = active_version(conn)
    v = version or (act["version_id"] if act else None)
    if not v or not _has_table(conn, "fact_market_legacy_monthly"):
        return dict(items=[], note="当前数据无旧口径（封闭/开放）数据")
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM fact_market_legacy_monthly WHERE version_id=? ORDER BY stat_date DESC, segment_code LIMIT ?",
        (v, limit))]
    return dict(version_id=v, items=rows,
                note="2025-11 之前 AMAC 月报按封闭式/开放式披露，之后切换为六分类；两套口径不可直接相加。")


@router.get("/latest")
def latest_snapshot(version: str | None = None, limit: int = 50, q: str = "",
                    conn: sqlite3.Connection = Depends(db)):
    act = active_version(conn)
    v = version or (act["version_id"] if act else None)
    if not v or not _has_table(conn, "fact_fund_latest"):
        return dict(items=[], total=0, note="当前数据无最新净值快照")
    where = "version_id=?"
    params: list = [v]
    if q:
        where += " AND (share_code LIKE ? OR fund_name LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    total = conn.execute(f"SELECT COUNT(*) c FROM fact_fund_latest WHERE {where}", params).fetchone()["c"]
    items = [dict(r) for r in conn.execute(
        f"SELECT * FROM fact_fund_latest WHERE {where} ORDER BY share_code LIMIT ?", (*params, limit))]
    return dict(version_id=v, total=total, items=items,
                note="最新净值快照覆盖东方财富公开接口的全部份额类别；与历史深度样本分开存储。")


@router.get("/demo/status")
def demo_status(conn: sqlite3.Connection = Depends(db)):
    """演示副本专用：当前是否已准备好一期可回放的真实月报。"""
    try:
        return demo_replay.status(conn, expected_db=DB_PATH)
    except Exception as exc:
        return dict(enabled=False, reason=f"演示状态不可用：{exc}")


@router.post("/demo/apply")
def demo_apply(conn: sqlite3.Connection = Depends(db)):
    """演示副本专用：导入数据包、校验、重算指标并替换当期数据。"""
    if not demo_replay.mode_enabled():
        raise HTTPException(403, "未开启演示模式，已拒绝执行")
    try:
        return demo_replay.apply_pack(conn, expected_db=DB_PATH)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        raise HTTPException(500, f"演示回放失败：{exc}")


@router.post("/live/preview")
def live_preview(payload: dict | None = Body(None)):
    from app.pipeline.live.runner import preview_live
    limit = int((payload or {}).get("limit") or 0)
    try:
        return preview_live(limit=limit)
    except Exception as exc:
        raise HTTPException(500, f"真实数据预览失败：{exc}")


@router.post("/live/update")
def live_update(payload: dict | None = Body(None)):
    from app.pipeline.live.runner import run_live_update
    p = payload or {}
    limit = int(p.get("limit") or 1200)
    months = int(p.get("amac_months") or 90)
    activate = bool(p.get("activate", True))
    force_deep = bool(p.get("force_deep", False))
    force_bulk = bool(p.get("force_bulk", False))
    rid = f"L{datetime.now().strftime('%Y%m%d%H%M%S')}"
    _bg(run_live_update, trigger=p.get("trigger") or "manual", activate=activate, limit=limit,
        amac_months=months, force_deep=force_deep, force_bulk=force_bulk, run_id=rid)
    return dict(run_id=rid, status="running",
                message="已启动真实数据采集：AMAC 官方月报 → 东财批量/深度接口 → 校验对账 → 更新当前数据集并刷新看板。")
