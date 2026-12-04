#!/usr/bin/env python
"""演示用：在“隔离副本”中回放一期官方月报的导入与刷新。

目的：当 AMAC 尚未发布新月报时，仍能用**真实历史月报**演示完整更新机制，
      且绝不修改当前生产库。

做法：
  prepare  复制当前 dashboard.db 到演示库，把最新一期（默认 2026-09）导出为
           增量数据包，然后从演示库中移除该期，使页面回到上一期。
  apply    读取数据包，执行“导入 → 校验 → 指标重算 → 替换当期数据 → 刷新”，
           把该期加回演示库；页面刷新后自动出现新一期，无需修改任何图表。

用法（项目根目录）：
    .venv/bin/python backend/scripts/demo_replay_month.py prepare
    .venv/bin/python backend/scripts/demo_replay_month.py apply

默认演示库 /tmp/fund_dash_demo/dashboard.db，数据包 /tmp/fund_dash_demo/pack。
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import DB_PATH  # noqa: E402
from app.pipeline import metrics  # noqa: E402

DEFAULT_DEMO_DB = Path("/tmp/fund_dash_demo/dashboard.db")
DEFAULT_PACK = Path("/tmp/fund_dash_demo/pack")


def _conn(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    return c


def _active(conn: sqlite3.Connection) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM dataset_version WHERE status='active' ORDER BY version_no DESC LIMIT 1"
    ).fetchone()
    if not row:
        raise SystemExit("当前数据库没有 active 数据，无法准备演示")
    return row


def _dates(conn: sqlite3.Connection, vid: str) -> list[str]:
    return [r["stat_date"] for r in conn.execute(
        "SELECT DISTINCT stat_date FROM fact_market_total_monthly WHERE version_id=? ORDER BY stat_date", (vid,))]


def _profile_for(conn: sqlite3.Connection, vid: str, stat_date: str, base: dict) -> dict:
    total = conn.execute(
        "SELECT * FROM fact_market_total_monthly WHERE version_id=? AND stat_date=?", (vid, stat_date)
    ).fetchone()
    if not total:
        raise SystemExit(f"缺少 {stat_date} 的官方合计")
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


def _update_version(conn: sqlite3.Connection, vid: str, stat_date: str, base_profile: dict) -> None:
    row = conn.execute("SELECT profile_json, label, notes FROM dataset_version WHERE version_id=?", (vid,)).fetchone()
    prof = json.loads(row["profile_json"] or "{}")
    prof = _profile_for(conn, vid, stat_date, prof)
    label = str(row["label"] or "")
    # 只替换标签中的统计期，避免引入版本号概念
    import re
    label = re.sub(r"\d{4}-\d{2}-\d{2}", stat_date, label)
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


def prepare(args) -> int:
    src = DB_PATH.resolve()
    demo = args.demo_db.resolve()
    pack = args.pack.resolve()
    if src == demo:
        raise SystemExit("演示库不能是生产库，请换一个 --demo-db 路径")
    if demo.exists() and not args.force:
        raise SystemExit(f"{demo} 已存在；如需重建请加 --force")
    demo.parent.mkdir(parents=True, exist_ok=True)
    print(f"[1/6] 复制当前数据库 -> {demo}（约 434MB，请稍候）")
    shutil.copy2(src, demo)

    conn = _conn(demo)
    try:
        act = _active(conn)
        vid = act["version_id"]
        dates = _dates(conn, vid)
        if len(dates) < 2:
            raise SystemExit("演示库至少需要两期月报")
        month = args.month or dates[-1]
        if month not in dates:
            raise SystemExit(f"演示库中没有 {month}；可选：{', '.join(dates[-6:])}")
        if month != dates[-1]:
            raise SystemExit("演示回放只支持最新一期，避免把统计期倒退到历史月份")
        prev = dates[dates.index(month) - 1]
        print(f"[2/6] 选定回放月份 {month}（回放前展示 {prev}）")

        pack.mkdir(parents=True, exist_ok=True)
        mm = pd.read_sql(
            "SELECT stat_date,category_code,fund_count,share_count,aum_yi,shares_yi,source,format,"
            "is_subtotal,source_url,published_at FROM fact_market_monthly WHERE version_id=? AND stat_date=? "
            "ORDER BY category_code", conn, params=(vid, month))
        if mm.empty:
            raise SystemExit(f"{month} 没有分类数据")
        mm_csv = pack / f"market_monthly_{month.replace('-', '')}.csv"
        # 文件名以表名开头，和数据中心上传规则保持一致；额外保留分类代码列
        mm.rename(columns={"category_code": "category"}).to_csv(mm_csv, index=False, encoding="utf-8-sig")
        total = dict(conn.execute(
            "SELECT * FROM fact_market_total_monthly WHERE version_id=? AND stat_date=?", (vid, month)).fetchone())
        coverage = [dict(r) for r in conn.execute(
            "SELECT * FROM coverage_stat WHERE version_id=? AND stat_date=?", (vid, month))]
        recon = [dict(r) for r in conn.execute(
            "SELECT * FROM reconciliation_result WHERE version_id=? ORDER BY check_code", (vid,))]
        (pack / "market_total.json").write_text(json.dumps(total, ensure_ascii=False, indent=2), encoding="utf-8")
        (pack / "coverage.json").write_text(json.dumps(coverage, ensure_ascii=False, indent=2), encoding="utf-8")
        (pack / "reconciliation.json").write_text(json.dumps(recon, ensure_ascii=False, indent=2), encoding="utf-8")
        (pack / "manifest.json").write_text(json.dumps(dict(
            version_id=vid, demo_db=str(demo), month=month, prev=prev,
            export_at=datetime.now().isoformat(timespec="seconds"), csv=str(mm_csv),
            note="演示副本使用真实 AMAC 历史月报；apply 时重新导入这一期。"),
            ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[3/6] 已导出数据包：{mm_csv.name} / market_total.json / coverage.json / reconciliation.json")

        with conn:
            conn.execute("DELETE FROM fact_market_monthly WHERE version_id=? AND stat_date=?", (vid, month))
            conn.execute("DELETE FROM fact_market_total_monthly WHERE version_id=? AND stat_date=?", (vid, month))
            conn.execute("DELETE FROM coverage_stat WHERE version_id=? AND stat_date=?", (vid, month))
            conn.execute("DELETE FROM reconciliation_result WHERE version_id=?", (vid,))
            conn.execute("DELETE FROM fact_category_contribution WHERE version_id=?", (vid,))
        n = _recompute_contrib(conn, vid)
        _update_version(conn, vid, prev, json.loads(act["profile_json"] or "{}"))
        print(f"[4/6] 已从演示库移除 {month}，当前展示 {prev}")
        print(f"[5/6] 已按剩余月份重算规模贡献 {n} 行")
        print(f"[6/6] 演示库就绪。启动：")
        print(f"      cd backend && FUND_DASH_DB={demo} FUND_DASH_DEMO_MODE=1 ../.venv/bin/python -m uvicorn app.main:app --port 8001")
        print("      前端：cd frontend && VITE_API_TARGET=http://127.0.0.1:8001 npm run dev -- --port 5174")
    finally:
        conn.close()
    return 0


def apply(args) -> int:
    demo = args.demo_db.resolve()
    pack = args.pack.resolve()
    if not demo.exists():
        raise SystemExit(f"演示库不存在：{demo}，请先执行 prepare")
    from app.services import demo_replay  # noqa: PLC0415

    conn = _conn(demo)
    try:
        result = demo_replay.apply_pack(conn, pack, expected_db=demo)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    finally:
        conn.close()
    for i, step in enumerate(result["steps"], 1):
        print(f"[{i}/{len(result['steps']) + 2}] {step}")
    print(f"[{len(result['steps']) + 1}/{len(result['steps']) + 2}] 已更新运行记录 {result['run_id']}")
    print(f"[{len(result['steps']) + 2}/{len(result['steps']) + 2}] 完成：{result['month']} 已生效，刷新页面即可看到新一期")
    return 0

def main() -> int:
    ap = argparse.ArgumentParser(description="隔离副本中回放一期真实月报的导入与刷新")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("prepare", prepare), ("apply", apply)):
        p = sub.add_parser(name)
        p.add_argument("--demo-db", type=Path, default=DEFAULT_DEMO_DB)
        p.add_argument("--pack", type=Path, default=DEFAULT_PACK)
        p.add_argument("--month", default=None, help="prepare 时指定回放月份，默认最新一期")
        p.add_argument("--force", action="store_true", help="prepare 时覆盖已有演示库")
        p.set_defaults(fn=fn)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
