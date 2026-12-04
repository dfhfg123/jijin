"""演示副本的“回放一期月报”服务。

只在显式开启演示模式时由 API 调用；生产库不会走这里。
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path

import pandas as pd

from app.config import DB_PATH
from app.pipeline import metrics

PACK_ENV = "FUND_DASH_DEMO_PACK"
MODE_ENV = "FUND_DASH_DEMO_MODE"
DEFAULT_PACK = Path("/tmp/fund_dash_demo/pack")


def pack_path() -> Path:
    return Path(os.environ.get(PACK_ENV, DEFAULT_PACK))


def mode_enabled() -> bool:
    return os.environ.get(MODE_ENV) == "1"


def _active(conn: sqlite3.Connection) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM dataset_version WHERE status='active' ORDER BY version_no DESC LIMIT 1"
    ).fetchone()
    if not row:
        raise ValueError("当前数据库没有 active 数据")
    return row


def _dates(conn: sqlite3.Connection, vid: str) -> list[str]:
    return [r["stat_date"] for r in conn.execute(
        "SELECT DISTINCT stat_date FROM fact_market_total_monthly WHERE version_id=? ORDER BY stat_date", (vid,))]


def _profile_for(conn: sqlite3.Connection, vid: str, stat_date: str, base: dict) -> dict:
    total = conn.execute(
        "SELECT * FROM fact_market_total_monthly WHERE version_id=? AND stat_date=?", (vid, stat_date)
    ).fetchone()
    if not total:
        raise ValueError(f"缺少 {stat_date} 的官方合计")
    fm = conn.execute(
        "SELECT MAX(stat_date) d FROM fact_fund_monthly WHERE version_id=? AND stat_date<=?", (vid, stat_date)
    ).fetchone()["d"]
    sample = conn.execute(
        "SELECT COALESCE(SUM(aum_yi),0) a FROM fact_fund_monthly WHERE version_id=? AND stat_date=?",
        (vid, fm)).fetchone()["a"] if fm else 0
    dates = _dates(conn, vid)
    p = dict(base)
    p.update(period_end=stat_date, period_count=len(dates),
             market_aum_yi=round(float(total["aum_yi"]), 2),
             official_funds=int(total["fund_count"]),
             sample_aum_yi=round(float(sample), 2),
             sample_coverage_pct=round(float(sample) / float(total["aum_yi"]) * 100, 2)
             if total["aum_yi"] else None)
    return p


def _update_version(conn: sqlite3.Connection, vid: str, stat_date: str) -> None:
    row = conn.execute("SELECT profile_json, label FROM dataset_version WHERE version_id=?", (vid,)).fetchone()
    prof = _profile_for(conn, vid, stat_date, json.loads(row["profile_json"] or "{}"))
    import re
    label = re.sub(r"\d{4}-\d{2}-\d{2}", stat_date, str(row["label"] or ""))
    with conn:
        conn.execute(
            "UPDATE dataset_version SET stat_period=?, label=?, profile_json=?, notes=? WHERE version_id=?",
            (stat_date, label, json.dumps(prof, ensure_ascii=False),
             f"演示副本 · 统计期末 {stat_date}｜用于回放一期真实月报的导入与刷新", vid))


def _recompute_contrib(conn: sqlite3.Connection, vid: str) -> int:
    mm = pd.read_sql(
        "SELECT stat_date,category_code,aum_yi FROM fact_market_monthly WHERE version_id=? ORDER BY stat_date",
        conn, params=(vid,))
    contrib = metrics.category_contribution_facts(mm)
    with conn:
        conn.execute("DELETE FROM fact_category_contribution WHERE version_id=?", (vid,))
        if not contrib.empty:
            out = contrib.copy()
            out.insert(0, "version_id", vid)
            out.to_sql("fact_category_contribution", conn, if_exists="append", index=False)
    return int(len(contrib))


def status(conn: sqlite3.Connection, pack: Path | None = None,
           expected_db: Path | None = None) -> dict:
    if not mode_enabled():
        return dict(enabled=False, reason="未开启演示模式")
    pack = pack or pack_path()
    manifest_path = pack / "manifest.json"
    if not manifest_path.exists():
        return dict(enabled=False, reason="未找到演示数据包，请先执行 prepare")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return dict(enabled=False, reason=f"演示数据包无法读取：{exc}")
    if expected_db and Path(str(manifest.get("demo_db", ""))).resolve() != expected_db.resolve():
        return dict(enabled=False, reason="演示数据包与当前数据库不匹配")
    act = _active(conn)
    dates = _dates(conn, act["version_id"])
    month = str(manifest.get("month"))
    return dict(enabled=True, month=month, prev=manifest.get("prev"),
                applied=month in dates, current=dates[-1] if dates else None,
                pack=str(pack), csv=manifest.get("csv"), run_hint="点击后导入 → 校验 → 指标 → 替换 → 刷新")


def apply_pack(conn: sqlite3.Connection, pack: Path | None = None,
               expected_db: Path | None = None) -> dict:
    pack = pack or pack_path()
    manifest = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
    if expected_db and Path(str(manifest.get("demo_db", ""))).resolve() != expected_db.resolve():
        raise ValueError("演示数据包与当前数据库不匹配，已拒绝执行")
    month = str(manifest["month"])
    csv = Path(str(manifest["csv"]))
    if not csv.exists():
        raise ValueError(f"数据包缺少 {csv}")
    act = _active(conn)
    vid = act["version_id"]
    existing = _dates(conn, vid)
    if month in existing:
        raise ValueError(f"{month} 已存在，无需重复导入；请重新执行 prepare")
    if existing and month <= existing[-1]:
        raise ValueError("只能把数据包作为下一期导入，不能插入/倒退历史月份")

    steps = [f"导入增量文件 {csv.name}"]
    df = pd.read_csv(csv, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    required = {"stat_date", "category", "fund_count", "aum_yi", "shares_yi"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"校验失败：缺少字段 {', '.join(sorted(missing))}")
    df["stat_date"] = df["stat_date"].str.strip()
    df = df[df["stat_date"] == month].drop_duplicates("category", keep="last")
    if df.empty:
        raise ValueError(f"校验失败：文件中没有 {month} 的数据")
    steps.append(f"校验通过：{len(df)} 个分类，统计期 {month}")

    total = json.loads((pack / "market_total.json").read_text(encoding="utf-8"))
    coverage = json.loads((pack / "coverage.json").read_text(encoding="utf-8"))
    recon = json.loads((pack / "reconciliation.json").read_text(encoding="utf-8"))
    steps.append("计算指标：分类规模、官方合计、规模贡献、覆盖率与对账")
    with conn:
        conn.execute("DELETE FROM fact_market_monthly WHERE version_id=? AND stat_date=?", (vid, month))
        conn.execute("DELETE FROM fact_market_total_monthly WHERE version_id=? AND stat_date=?", (vid, month))
        conn.execute("DELETE FROM coverage_stat WHERE version_id=? AND stat_date=?", (vid, month))
        conn.execute("DELETE FROM reconciliation_result WHERE version_id=?", (vid,))
        for _, r in df.iterrows():
            conn.execute(
                "INSERT INTO fact_market_monthly(version_id,stat_date,category_code,fund_count,share_count,"
                "aum_yi,shares_yi,source,format,is_subtotal,source_url,published_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (vid, month, r["category"], int(float(r["fund_count"] or 0)), int(float(r.get("share_count") or 0)),
                 float(r["aum_yi"]), float(r["shares_yi"]), r.get("source", "AMAC"),
                 r.get("format", "six_category"), int(float(r.get("is_subtotal") or 0)),
                 r.get("source_url") or None, r.get("published_at") or None))
        conn.execute(
            "INSERT INTO fact_market_total_monthly(version_id,stat_date,fund_count,share_count,aum_yi,shares_yi,"
            "manager_count,non_money_aum_yi,mom_aum_pct,yoy_aum_pct,format,source_url,published_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (vid, month, total.get("fund_count"), total.get("share_count"), total.get("aum_yi"),
             total.get("shares_yi"), total.get("manager_count"), total.get("non_money_aum_yi"),
             total.get("mom_aum_pct"), total.get("yoy_aum_pct"), total.get("format", "six_category"),
             total.get("source_url"), total.get("published_at")))
        for r in coverage:
            conn.execute(
                "INSERT INTO coverage_stat(version_id,stat_date,scope,key,tracked_count,official_count,"
                "tracked_aum_yi,official_aum_yi,coverage_pct) VALUES(?,?,?,?,?,?,?,?,?)",
                (vid, r["stat_date"], r["scope"], r["key"], r["tracked_count"], r["official_count"],
                 r["tracked_aum_yi"], r["official_aum_yi"], r["coverage_pct"]))
        for r in recon:
            conn.execute(
                "INSERT INTO reconciliation_result(version_id,check_code,status,expected,actual,diff_pct,message) "
                "VALUES(?,?,?,?,?,?,?)",
                (vid, r["check_code"], r["status"], r["expected"], r["actual"], r["diff_pct"], r["message"]))
    n = _recompute_contrib(conn, vid)
    _update_version(conn, vid, month)
    steps.append(f"指标写入完成：规模贡献 {n} 行")

    run_id = f"D{datetime.now().strftime('%Y%m%d%H%M%S')}"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rows = dict(fact_market_monthly=len(df), fact_market_total_monthly=1,
                coverage_stat=len(coverage), reconciliation_result=len(recon),
                fact_category_contribution=n)
    summary = f"演示回放：官方月报推进到 {month}，市场总量与结构已刷新。"
    with conn:
        conn.execute(
            "INSERT INTO ingest_run(run_id,version_id,mode,trigger,started_at,finished_at,status,stage,progress,"
            "log,stats_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, vid, "demo_import", "manual", now, now, "success", "完成", 100,
             f"演示回放：导入 {csv.name}\n校验通过：{len(df)} 个分类\n指标重算并替换 {month} 当期数据\n"
             "看板刷新，无需逐张修改图表\n",
             json.dumps(dict(version_id=vid, stat_period=month, rows=rows,
                             changes=dict(summary=summary)), ensure_ascii=False)))
    steps.append("已替换当期数据并写入运行记录")
    return dict(ok=True, month=month, run_id=run_id, rows=rows, steps=steps, summary=summary)


def production_guard(expected_db: Path | None = None) -> None:
    """API 调用前确认当前库不是生产库（由调用方传 DB_PATH）。"""
    if expected_db is None:
        expected_db = DB_PATH
    if expected_db.resolve() == DB_PATH.resolve() and not mode_enabled():
        raise ValueError("未开启演示模式")
