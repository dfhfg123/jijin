"""SQLite 访问层：建库、连接、版本激活。"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from app.config import APP_NAME, DB_PATH, PROCESSED_DIR

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

SOURCE_LICENSES = {
    "AMAC": "公开统计月报，可引用并注明来源；PDF 解析结果需保留原报告链接与页面快照。",
    "EASTMONEY": "公开网页/接口采集，仅用于研究演示；正式生产应替换为持牌数据商（Wind/Choice/iFinD/聚源）。",
    "AKSHARE": "开源采集工具（MIT），本身不提供数据授权，仅用于 POC/运维脚本。",
    "MANUAL": "人工整理或客户授权文件，使用时需确认原始授权范围。",
}

SOURCES = [
    dict(source_id="AMAC", source_name="中国证券投资基金业协会 · 公募基金市场数据",
         source_type="官方统计", layer="市场宏观数据",
         coverage="全市场公募基金数量/规模/份额/分类结构（月度）",
         url="https://www.amac.org.cn/", update_freq="月度", status="样例模拟"),
    dict(source_id="EASTMONEY", source_name="东方财富 · 天天基金",
         source_type="基金产品数据", layer="基金产品数据",
         coverage="基金基础信息、净值、规模份额、费率、新发基金",
         url="https://fund.eastmoney.com/", update_freq="日度", status="样例模拟"),
    dict(source_id="AKSHARE", source_name="AKShare",
         source_type="采集工具", layer="数据采集工具",
         coverage="公募基金接口封装（基金列表/历史净值/规模）",
         url="https://akshare.akfamily.xyz/", update_freq="按需", status="未接入"),
    dict(source_id="MANUAL", source_name="人工整理 Excel / CSV",
         source_type="文件导入", layer="补充与修正",
         coverage="官方报告整理数据、外部补充字段、历史数据回补",
         url="", update_freq="按需", status="可用"),
]


def connect(path: Path | None = None) -> sqlite3.Connection:
    p = Path(path or DB_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


MIGRATIONS = {
    "fact_market_monthly": {
        "format": "TEXT DEFAULT 'six_category'",
        "is_subtotal": "INTEGER DEFAULT 0",
        "source_url": "TEXT",
        "published_at": "TEXT",
    },
    "fact_market_total_monthly": {
        "format": "TEXT DEFAULT 'six_category'",
        "source_url": "TEXT",
        "published_at": "TEXT",
    },
    "fact_fund_monthly": {
        "period_type": "TEXT DEFAULT 'month'",
        "subscribe_yi": "REAL",
        "redeem_yi": "REAL",
        "flow_method": "TEXT",
    },
    "fact_fund_nav": {
        "nav_unit": "REAL",
        "source": "TEXT",
    },
    "dim_fund": {
        "full_name": "TEXT",
        "manager_person": "TEXT",
    },
    "dim_share_class": {
        "currency": "TEXT DEFAULT 'CNY'",
        "is_backend": "INTEGER DEFAULT 0",
    },
    "data_source": {
        "license_note": "TEXT",
        "last_attempt_at": "TEXT",
    },
    "source_snapshot": {
        "version_id": "TEXT",
    },
    "dataset_version": {
        "profile_json": "TEXT",
    },
}


def migrate_schema(conn: sqlite3.Connection) -> None:
    """为已存在的演示库补齐新增字段；新库由 schema.sql 直接创建。"""
    for table, cols in MIGRATIONS.items():
        existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        if not existing:
            continue
        for name, ddl in cols.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
    conn.commit()


def init_db(path: Path | None = None) -> None:
    p = Path(path or DB_PATH)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    conn = connect(p)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        migrate_schema(conn)
        if conn.execute("SELECT COUNT(*) c FROM data_source").fetchone()["c"] == 0:
            conn.executemany(
                "INSERT INTO data_source(source_id,source_name,source_type,layer,coverage,url,update_freq,status) "
                "VALUES(:source_id,:source_name,:source_type,:layer,:coverage,:url,:update_freq,:status)", SOURCES)
        for sid, note in SOURCE_LICENSES.items():
            conn.execute("UPDATE data_source SET license_note=? WHERE source_id=? "
                         "AND (license_note IS NULL OR license_note='')", (note, sid))
        conn.commit()
    finally:
        conn.close()


def active_version(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM dataset_version WHERE status='active' ORDER BY version_no DESC LIMIT 1").fetchone()


def resolve_version(conn: sqlite3.Connection, version_id: str | None = None) -> str:
    if version_id:
        row = conn.execute("SELECT version_id FROM dataset_version WHERE version_id=?", (version_id,)).fetchone()
        if row:
            return row["version_id"]
    act = active_version(conn)
    if not act:
        raise RuntimeError("尚无可用数据版本，请先在数据中心执行一次数据更新")
    return act["version_id"]


def next_version_no(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COALESCE(MAX(version_no),0) m FROM dataset_version").fetchone()
    return int(row["m"]) + 1


def new_version_id(conn: sqlite3.Connection) -> str:
    return f"V{next_version_no(conn):03d}-{datetime.now().strftime('%Y%m%d%H%M%S')}"


def activate(conn: sqlite3.Connection, version_id: str) -> None:
    with conn:
        conn.execute("UPDATE dataset_version SET status='archived' WHERE status='active'")
        conn.execute("UPDATE dataset_version SET status='active' WHERE version_id=?", (version_id,))


def delete_version(conn: sqlite3.Connection, version_id: str) -> None:
    tables = [r["name"] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    with conn:
        for t in tables:
            cols = [c["name"] for c in conn.execute(f"PRAGMA table_info({t})")]
            if "version_id" in cols:
                conn.execute(f"DELETE FROM {t} WHERE version_id=?", (version_id,))
        conn.execute("DELETE FROM dataset_version WHERE version_id=?", (version_id,))


def prune_versions(conn: sqlite3.Connection, keep_version_id: str) -> list[str]:
    """只保留当前数据集；删除其他历史版本及关联事实行。"""
    old = [r["version_id"] for r in conn.execute(
        "SELECT version_id FROM dataset_version WHERE version_id<>?", (keep_version_id,))]
    for vid in old:
        delete_version(conn, vid)
    return old
