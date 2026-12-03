"""查询服务：API 层直接消费的只读查询，全部按 version_id 隔离。"""
from __future__ import annotations

import json
import sqlite3

import pandas as pd
from typing import Any

from app.config import CATEGORY_MASTER

CAT_NAME = {c[0]: c[1] for c in CATEGORY_MASTER}
MONEY = {c[0] for c in CATEGORY_MASTER if c[4] == 1}


def rows(cur: sqlite3.Cursor) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


def one(cur: sqlite3.Cursor) -> dict | None:
    r = cur.fetchone()
    return dict(r) if r else None


def stat_dates(conn: sqlite3.Connection, vid: str) -> list[str]:
    return [r["stat_date"] for r in conn.execute(
        "SELECT stat_date FROM fact_market_total_monthly WHERE version_id=? ORDER BY stat_date", (vid,))]


def latest_stat_date(conn: sqlite3.Connection, vid: str) -> str | None:
    r = conn.execute("SELECT MAX(stat_date) d FROM fact_market_total_monthly WHERE version_id=?", (vid,)).fetchone()
    return r["d"] if r else None


def latest_fund_stat_date(conn: sqlite3.Connection, vid: str, on_or_before: str | None = None) -> str | None:
    """产品明细的期末日期；官方月报与产品季度/日度数据不一定同日。"""
    if on_or_before:
        r = conn.execute("SELECT MAX(stat_date) d FROM fact_fund_monthly WHERE version_id=? AND stat_date<=?",
                         (vid, on_or_before)).fetchone()
    else:
        r = conn.execute("SELECT MAX(stat_date) d FROM fact_fund_monthly WHERE version_id=?", (vid,)).fetchone()
    return r["d"] if r else None


def latest_rank_date(conn: sqlite3.Connection, vid: str, on_or_before: str | None = None) -> str | None:
    if on_or_before:
        r = conn.execute("SELECT MAX(stat_date) d FROM fact_manager_rank WHERE version_id=? AND stat_date<=?",
                         (vid, on_or_before)).fetchone()
    else:
        r = conn.execute("SELECT MAX(stat_date) d FROM fact_manager_rank WHERE version_id=?", (vid,)).fetchone()
    return r["d"] if r else None


def version_meta(conn: sqlite3.Connection, vid: str) -> dict:
    r = one(conn.execute("SELECT * FROM dataset_version WHERE version_id=?", (vid,)))
    if not r:
        return {}
    q = json.loads(r["quality_json"] or "{}")
    r["quality"] = q
    r["sources"] = json.loads(r["source_summary"] or "[]")
    r["profile"] = json.loads(r.get("profile_json") or "{}")
    return r


def meta(conn: sqlite3.Connection, vid: str) -> dict:
    dates = stat_dates(conn, vid)
    cats = rows(conn.execute(
        "SELECT category_code, category_name, level, parent_code, is_money_market FROM dim_category "
        "WHERE version_id=? AND level=1 ORDER BY rowid", (vid,)))
    for c in cats:
        c["sample_fund_count"] = conn.execute(
            "SELECT COUNT(*) c FROM dim_fund WHERE version_id=? AND category_code=?",
            (vid, c["category_code"])).fetchone()["c"]
    managers = rows(conn.execute(
        "SELECT d.manager_id, d.manager_name, d.short_name, "
        "(SELECT COUNT(*) FROM dim_fund f WHERE f.version_id=d.version_id AND f.manager_id=d.manager_id) AS sample_fund_count, "
        "(SELECT non_money_aum_yi FROM fact_manager_rank r WHERE r.version_id=d.version_id AND r.manager_id=d.manager_id "
        " ORDER BY stat_date DESC LIMIT 1) AS non_money_aum_yi "
        "FROM dim_manager d WHERE d.version_id=? ORDER BY non_money_aum_yi DESC", (vid,)))
    v = version_meta(conn, vid)
    latest = latest_stat_date(conn, vid)
    fund_date = latest_fund_stat_date(conn, vid, latest)
    sample_total = conn.execute(
        "SELECT COALESCE(SUM(aum_yi),0) a FROM fact_fund_monthly WHERE version_id=? AND stat_date=?",
        (vid, fund_date)).fetchone()["a"] if fund_date else {"a": 0}
    market_total = conn.execute(
        "SELECT COALESCE(aum_yi,0) a FROM fact_market_total_monthly WHERE version_id=? AND stat_date=?",
        (vid, latest)).fetchone()["a"]
    return dict(
        stat_dates=dates,
        latest_stat_date=latest,
        categories=cats,
        managers=managers,
        version=dict(version_id=v.get("version_id"), version_no=v.get("version_no"), label=v.get("label"),
                     stat_period=v.get("stat_period"), created_at=v.get("created_at"),
                     is_sample=bool(v.get("is_sample")), notes=v.get("notes"),
                     quality=v.get("quality") or {}),
        data_updated_at=v.get("created_at"),
        sample=dict(stat_date=fund_date, sample_aum_yi=round(float(sample_total or 0), 2),
                    market_aum_yi=round(float(market_total or 0), 2),
                    tracked_fund_count=conn.execute("SELECT COUNT(*) c FROM dim_fund WHERE version_id=?", (vid,)).fetchone()["c"],
                    tracked_share_count=conn.execute("SELECT COUNT(*) c FROM dim_share_class WHERE version_id=?", (vid,)).fetchone()["c"],
                    coverage_pct=round(float(sample_total or 0) / float(market_total) * 100, 2) if market_total else None),
        disclaimer="本系统为市场研究与数据分析工具，不构成投资建议，不提供基金交易能力。",
    )


def market_overview(conn: sqlite3.Connection, vid: str, stat_date: str | None) -> dict:
    stat_date = stat_date or latest_stat_date(conn, vid)
    cur = one(conn.execute(
        "SELECT * FROM fact_market_total_monthly WHERE version_id=? AND stat_date=?", (vid, stat_date)))
    if not cur:
        return {}
    order = stat_dates(conn, vid)
    idx = order.index(stat_date)
    prev = order[idx - 1] if idx > 0 else None
    prev_row = one(conn.execute(
        "SELECT * FROM fact_market_total_monthly WHERE version_id=? AND stat_date=?", (vid, prev))) if prev else None
    v = version_meta(conn, vid)

    def pct(cur_v, prev_v):
        if prev_v in (None, 0) or cur_v is None:
            return None
        return round((cur_v - prev_v) / prev_v * 100, 2)

    fund_date = latest_fund_stat_date(conn, vid, stat_date)
    sample = one(conn.execute(
        "SELECT COALESCE(SUM(aum_yi),0) a, COUNT(DISTINCT fund_id) f, COUNT(DISTINCT share_id) s "
        "FROM fact_fund_monthly WHERE version_id=? AND stat_date=?", (vid, fund_date))) if fund_date else \
        dict(a=0, f=0, s=0)
    tracked = one(conn.execute(
        "SELECT (SELECT COUNT(*) FROM dim_fund WHERE version_id=?) f, "
        "(SELECT COUNT(*) FROM dim_share_class WHERE version_id=?) s", (vid, vid)))
    mmf = one(conn.execute(
        "SELECT COALESCE(aum_yi,0) a FROM fact_market_monthly WHERE version_id=? AND stat_date=? AND category_code='MMF'",
        (vid, stat_date)))
    new_funds = conn.execute(
        "SELECT COUNT(*) c FROM fact_issue WHERE version_id=? AND establish_date IS NOT NULL "
        "AND establish_date BETWEEN date(?, '-3 months') AND ?", (vid, stat_date, stat_date)).fetchone()["c"]
    in_issue = conn.execute(
        "SELECT COUNT(*) c FROM fact_issue WHERE version_id=? AND status='发行中' AND issue_start<=?",
        (vid, stat_date)).fetchone()["c"]

    kpis = [
        dict(key="total_aum", label="公募基金总规模", value=round(cur["aum_yi"], 2), unit="亿元",
             mom_pct=pct(cur["aum_yi"], prev_row["aum_yi"] if prev_row else None),
             yoy_pct=cur["yoy_aum_pct"] and round(cur["yoy_aum_pct"], 2),
             caliber="官方行业统计口径 · 全市场", drill="/funds?scope=sample",
             highlight=True),
        dict(key="fund_count", label="基金数量（主产品口径）", value=cur["fund_count"], unit="只",
             mom_pct=None, yoy_pct=None, caliber="按主产品归并，A/C 类不重复计数",
             drill="/funds?scope=sample", highlight=False),
        dict(key="share_count", label="基金份额规模", value=round(cur["shares_yi"], 2), unit="亿份",
             mom_pct=pct(cur["shares_yi"], prev_row["shares_yi"] if prev_row else None),
             yoy_pct=None, caliber="官方披露的基金份额合计（非份额类别数量）", drill=None, highlight=False),
        dict(key="non_money_aum", label="非货币基金规模", value=round(cur["non_money_aum_yi"], 2), unit="亿元",
             mom_pct=pct(cur["non_money_aum_yi"], prev_row["non_money_aum_yi"] if prev_row else None),
             yoy_pct=None, caliber="剔除货币市场型基金", drill="/funds?category=NON_MONEY", highlight=False),
        dict(key="manager_count", label="基金管理人数量", value=cur["manager_count"], unit="家",
             mom_pct=None, yoy_pct=None, caliber="统计期内有存续产品的管理人", drill="/research?tab=managers", highlight=False),
        dict(key="sample_coverage", label="产品明细样本覆盖率",
             value=round(float(sample["a"] or 0) / float(cur["aum_yi"]) * 100, 2) if cur["aum_yi"] else None,
             unit="%", mom_pct=None, yoy_pct=None, caliber="样本规模/全市场规模，明细合计不等于行业总规模",
             drill=None, highlight=False),
    ]
    return dict(
        stat_date=stat_date,
        prev_stat_date=prev,
        data_updated_at=v.get("created_at"),
        version_id=vid,
        version_label=v.get("label"),
        is_sample=bool(v.get("is_sample")),
        kpis=kpis,
        sample=dict(stat_date=fund_date, aum_yi=round(float(sample["a"] or 0), 2), fund_count=int(sample["f"] or 0),
                    share_count=int(sample["s"] or 0), tracked_fund_count=int(tracked["f"] or 0),
                    tracked_share_count=int(tracked["s"] or 0),
                    coverage_pct=round(float(sample["a"] or 0) / float(cur["aum_yi"]) * 100, 2) if cur["aum_yi"] else None),
        money_market_aum_yi=round(float(mmf["a"] if mmf else 0), 2),
        new_established_3m=int(new_funds),
        in_issue_count=int(in_issue),
        quality=v.get("quality", {}),
        caliber_note="基金数量按主产品归并统计；规模为期末披露规模，非实时；增量不等于资金净流入。",
    )


def market_trends(conn: sqlite3.Connection, vid: str, months: int = 12,
                  category: str | None = None, stat_date: str | None = None) -> dict:
    dates = stat_dates(conn, vid)
    if stat_date and stat_date in dates:
        dates = [d for d in dates if d <= stat_date]
    sel = dates[-months:] if months else dates
    placeholders = ",".join("?" * len(sel))
    total = rows(conn.execute(
        f"SELECT stat_date, aum_yi, fund_count, non_money_aum_yi, mom_aum_pct FROM fact_market_total_monthly "
        f"WHERE version_id=? AND stat_date IN ({placeholders}) ORDER BY stat_date", (vid, *sel)))
    if category and category != "all":
        cats = [category]
    else:
        cats = [c["category_code"] for c in rows(conn.execute(
            "SELECT category_code FROM dim_category WHERE version_id=? AND level=1 ORDER BY rowid", (vid,)))]
    ph2 = ",".join("?" * len(cats))
    cat_series = rows(conn.execute(
        f"SELECT stat_date, category_code, aum_yi, fund_count FROM fact_market_monthly "
        f"WHERE version_id=? AND stat_date IN ({placeholders}) AND category_code IN ({ph2}) "
        f"ORDER BY stat_date", (vid, *sel, *cats)))
    by_cat: dict[str, list] = {}
    for r in cat_series:
        by_cat.setdefault(r["category_code"], []).append(
            dict(stat_date=r["stat_date"], aum_yi=round(r["aum_yi"], 2), fund_count=r["fund_count"]))
    return dict(
        months=months,
        range=dict(start=sel[0] if sel else None, end=sel[-1] if sel else None),
        total=[dict(stat_date=r["stat_date"], aum_yi=round(r["aum_yi"], 2), fund_count=r["fund_count"],
                    non_money_aum_yi=round(r["non_money_aum_yi"] or 0, 2),
                    mom_pct=round(r["mom_aum_pct"], 2) if r["mom_aum_pct"] is not None else None) for r in total],
        categories=[dict(category_code=k, category_name=CAT_NAME.get(k, k), series=v) for k, v in by_cat.items()],
        unit=dict(aum_yi="亿元", fund_count="只"),
    )


def market_structure(conn: sqlite3.Connection, vid: str, stat_date: str | None,
                     metric: str = "aum_yi") -> dict:
    stat_date = stat_date or latest_stat_date(conn, vid)
    metric = metric if metric in ("aum_yi", "fund_count", "share_count") else "aum_yi"
    data = rows(conn.execute(
        "SELECT m.category_code, m.aum_yi, m.fund_count, m.share_count, m.shares_yi "
        "FROM fact_market_monthly m WHERE m.version_id=? AND m.stat_date=? ORDER BY m.aum_yi DESC",
        (vid, stat_date)))
    legacy = False
    if not data:
        legacy_rows = rows(conn.execute(
            "SELECT segment_code, fund_count, shares_yi, aum_yi FROM fact_market_legacy_monthly "
            "WHERE version_id=? AND stat_date=? AND segment_code IN ('CLOSED','OPEN') ORDER BY aum_yi DESC",
            (vid, stat_date)))
        if legacy_rows:
            legacy = True
            data = [dict(category_code=r["segment_code"],
                         category_name={"CLOSED": "封闭式基金", "OPEN": "开放式基金"}.get(r["segment_code"], r["segment_code"]),
                         aum_yi=r["aum_yi"], fund_count=r["fund_count"], share_count=None,
                         shares_yi=r["shares_yi"]) for r in legacy_rows]
            metric = "shares_yi" if metric == "share_count" else metric
    total = sum(r[metric] or 0 for r in data) or 0
    prev_dates = [d for d in stat_dates(conn, vid) if d < stat_date]
    prev = prev_dates[-1] if prev_dates else None
    prev_map = {}
    if prev and legacy:
        prev_map = {r["segment_code"]: r["shares_yi" if metric == "shares_yi" else metric]
                    for r in rows(conn.execute(
                        "SELECT segment_code, fund_count, shares_yi, aum_yi FROM fact_market_legacy_monthly "
                        "WHERE version_id=? AND stat_date=? AND segment_code IN ('CLOSED','OPEN')",
                        (vid, prev)))}
    elif prev:
        prev_map = {r["category_code"]: r[metric] for r in rows(conn.execute(
            "SELECT category_code, aum_yi, fund_count, share_count FROM fact_market_monthly "
            "WHERE version_id=? AND stat_date=?",
            (vid, prev)))}
    out = []
    for r in data:
        val = r[metric] or 0
        p0 = prev_map.get(r["category_code"])
        out.append(dict(
            category_code=r["category_code"], category_name=r.get("category_name") or CAT_NAME.get(r["category_code"], r["category_code"]),
            aum_yi=round(r["aum_yi"] or 0, 2), fund_count=r["fund_count"], share_count=r["share_count"],
            shares_yi=round(r["shares_yi"] or 0, 2),
            value=round(val, 2), share_pct=round(val / total * 100, 2) if total else None,
            mom_pct=round((val - p0) / p0 * 100, 2) if p0 else None,
            is_money_market=r["category_code"] in MONEY,
            drill=None if legacy else f"/funds?category={r['category_code']}",
        ))
    note = ("2025-10 及更早的 AMAC 月报按封闭式/开放式披露，当前展示旧口径结构；"
            "该口径与 2025-11 起的六分类不可直接相加。" if legacy else
            "QDII、港股通为投资区域标签，不作为独立分类参与加总，避免重复计算市场份额。")
    return dict(stat_date=stat_date, metric=metric, total=round(total, 2),
                total_unit={"aum_yi": "亿元", "fund_count": "只", "share_count": "个", "shares_yi": "亿份"}.get(metric, "亿元"),
                items=out, legacy=legacy, note=note)


def manager_ranking(conn: sqlite3.Connection, vid: str, stat_date: str | None,
                    sort: str = "non_money_aum_yi", limit: int = 10) -> list[dict]:
    stat_date = latest_rank_date(conn, vid, stat_date or latest_stat_date(conn, vid))
    if not stat_date:
        return [], dict(stat_date=None, top10_share_pct=None, total_managers=0,
                        caliber="暂无管理人排名数据")
    sort = sort if sort in ("non_money_aum_yi", "aum_yi", "rank_change", "fund_count") else "non_money_aum_yi"
    data = rows(conn.execute(
        f"SELECT r.*, d.manager_name, d.short_name FROM fact_manager_rank r "
        f"JOIN dim_manager d ON d.version_id=r.version_id AND d.manager_id=r.manager_id "
        f"WHERE r.version_id=? AND r.stat_date=? ORDER BY r.{sort} DESC LIMIT ?", (vid, stat_date, limit)))
    total_aum = conn.execute(
        "SELECT COALESCE(SUM(aum_yi),0) a FROM fact_manager_rank WHERE version_id=? AND stat_date=?",
        (vid, stat_date)).fetchone()["a"]
    top10 = conn.execute(
        "SELECT COALESCE(SUM(x.aum_yi),0) a FROM (SELECT aum_yi FROM fact_manager_rank "
        "WHERE version_id=? AND stat_date=? ORDER BY non_money_aum_yi DESC LIMIT 10) x",
        (vid, stat_date)).fetchone()["a"]
    out = []
    for r in data:
        out.append(dict(
            manager_id=r["manager_id"], manager_name=r["manager_name"], short_name=r["short_name"],
            aum_yi=round(r["aum_yi"], 2), non_money_aum_yi=round(r["non_money_aum_yi"], 2),
            fund_count=r["fund_count"], rank=r["rank"], prev_rank=r["prev_rank"],
            rank_change=r["rank_change"], market_share_pct=round(r["market_share_pct"], 2),
            drill=f"/managers/{r['manager_id']}", is_sample_scope=True,
        ))
    return out, dict(stat_date=stat_date, top10_share_pct=round(float(top10) / float(total_aum) * 100, 2) if total_aum else None,
                     total_managers=conn.execute(
                         "SELECT COUNT(*) c FROM fact_manager_rank WHERE version_id=? AND stat_date=?",
                         (vid, stat_date)).fetchone()["c"],
                     caliber="管理人规模为产品明细样本口径（不含未纳入样本的产品），用于结构对比而非行业全量。")


def market_dynamics(conn: sqlite3.Connection, vid: str, stat_date: str | None) -> dict:
    stat_date = stat_date or latest_stat_date(conn, vid)
    cats = rows(conn.execute(
        "SELECT * FROM fact_category_contribution WHERE version_id=? AND period_type='mom' AND period_end=? "
        "ORDER BY delta_aum DESC", (vid, stat_date)))
    for c in cats:
        c["category_name"] = CAT_NAME.get(c["category_code"], c["category_code"])
        c["delta_aum"] = round(c["delta_aum"], 2)
        c["contribution_pct"] = round(c["contribution_pct"], 2) if c["contribution_pct"] is not None else None
        c["growth_pct"] = round(c["growth_pct"], 2) if c["growth_pct"] is not None else None
    new = rows(conn.execute(
        "SELECT i.issue_id, i.fund_id, i.establish_date, i.raised_amount_yi, i.status, f.fund_name, "
        "f.category_code, f.manager_name FROM fact_issue i JOIN dim_fund f "
        "ON f.version_id=i.version_id AND f.fund_id=i.fund_id "
        "WHERE i.version_id=? AND i.establish_date BETWEEN date(?, '-3 months') AND ? "
        "ORDER BY i.raised_amount_yi DESC LIMIT 8", (vid, stat_date, stat_date)))
    for n in new:
        n["category_name"] = CAT_NAME.get(n["category_code"], n["category_code"])
        n["raised_amount_yi"] = round(n["raised_amount_yi"] or 0, 2)
    rank_date = latest_rank_date(conn, vid, stat_date)
    rank_changes = []
    if rank_date:
        rank_changes = rows(conn.execute(
            "SELECT r.manager_id, d.manager_name, r.rank, r.prev_rank, r.rank_change, r.non_money_aum_yi "
            "FROM fact_manager_rank r JOIN dim_manager d ON d.version_id=r.version_id AND d.manager_id=r.manager_id "
            "WHERE r.version_id=? AND r.stat_date=? AND r.rank_change<>0 "
            "ORDER BY ABS(r.rank_change) DESC, r.rank_change DESC LIMIT 6", (vid, rank_date)))
    scale_moves = []
    fdates = [d for d in rows(conn.execute(
        "SELECT DISTINCT stat_date FROM fact_fund_monthly WHERE version_id=? ORDER BY stat_date", (vid,)))
        if d["stat_date"] <= stat_date]
    fprev = fdates[-2]["stat_date"] if len(fdates) > 1 else None
    fcur = fdates[-1]["stat_date"] if fdates else None
    if fprev and fcur:
        scale_moves = rows(conn.execute(
            "WITH cur AS (SELECT fund_id, SUM(aum_yi) a FROM fact_fund_monthly WHERE version_id=? AND stat_date=? GROUP BY fund_id), "
            "pre AS (SELECT fund_id, SUM(aum_yi) a FROM fact_fund_monthly WHERE version_id=? AND stat_date=? GROUP BY fund_id) "
            "SELECT c.fund_id, d.fund_name, d.category_code, d.manager_name, c.a - p.a AS delta, p.a AS prev_aum "
            "FROM cur c JOIN pre p ON p.fund_id=c.fund_id JOIN dim_fund d ON d.version_id=? AND d.fund_id=c.fund_id "
            "WHERE p.a > 0.5 ORDER BY ABS(c.a-p.a) DESC LIMIT 8",
            (vid, fcur, vid, fprev, vid)))
        for s in scale_moves:
            s["delta"] = round(s["delta"], 2)
            s["prev_aum"] = round(s["prev_aum"], 2)
            s["delta_pct"] = round(s["delta"] / s["prev_aum"] * 100, 2) if s["prev_aum"] else None
            s["category_name"] = CAT_NAME.get(s["category_code"], s["category_code"])
    return dict(stat_date=stat_date, fund_stat_date=fcur, prev_stat_date=fprev,
                category_growth=cats, new_established=new, rank_changes=rank_changes, scale_moves=scale_moves,
                note="以上均为可由数据复算的事实项，系统不生成未经数据验证的市场点评。")


def category_contribution(conn: sqlite3.Connection, vid: str, period_type: str = "ytd",
                          stat_date: str | None = None) -> dict:
    stat_date = stat_date or latest_stat_date(conn, vid)
    data = rows(conn.execute(
        "SELECT * FROM fact_category_contribution WHERE version_id=? AND period_type=? AND period_end=?",
        (vid, period_type, stat_date)))
    if not data:
        data = rows(conn.execute(
            "SELECT * FROM fact_category_contribution WHERE version_id=? AND period_end=? "
            "ORDER BY period_type LIMIT 6", (vid, stat_date)))
    total_delta = sum(d["delta_aum"] for d in data)
    for d in data:
        d["category_name"] = CAT_NAME.get(d["category_code"], d["category_code"])
        d["delta_aum"] = round(d["delta_aum"], 2)
        d["contribution_pct"] = round(d["contribution_pct"], 2) if d["contribution_pct"] is not None else None
        d["growth_pct"] = round(d["growth_pct"], 2) if d["growth_pct"] is not None else None
    data.sort(key=lambda x: (x["delta_aum"] or 0), reverse=True)
    return dict(period_type=period_type, period_start=data[0]["period_start"] if data else None,
                period_end=stat_date, total_delta=round(total_delta, 2), items=data,
                note="贡献率 = 类别规模变化 / 全市场规模变化；当全市场变化为负时，贡献率符号不表示正向增长贡献，需结合变化量解读。")


def _primary_shares(conn: sqlite3.Connection, vid: str) -> dict[str, dict]:
    """每个主产品选一个代表份额（优先 A 类），避免同一产品多份额重复出现在列表中。"""
    data = rows(conn.execute(
        "SELECT share_id, fund_id, share_code, share_class FROM dim_share_class WHERE version_id=?", (vid,)))
    best: dict[str, dict] = {}
    for r in data:
        cur = best.get(r["fund_id"])
        if cur is None or (cur["share_class"] != "A" and r["share_class"] == "A"):
            best[r["fund_id"]] = r
    return best


def fund_list(conn: sqlite3.Connection, vid: str, stat_date: str | None, q: str = "", category: str = "",
              manager_id: str = "", inception_from: str = "", inception_to: str = "",
              sort: str = "aum_yi", order: str = "desc", page: int = 1, size: int = 20,
              share_scope: str = "master") -> dict:
    stat_date = stat_date or latest_stat_date(conn, vid)
    fund_date = latest_fund_stat_date(conn, vid, stat_date)
    primary = _primary_shares(conn, vid)
    where = ["f.version_id=?"]
    params: list[Any] = [vid]
    if category and category not in ("", "all"):
        if category == "NON_MONEY":
            where.append("f.is_money_market=0")
        else:
            where.append("f.category_code=?")
            params.append(category)
    if manager_id:
        where.append("f.manager_id=?")
        params.append(manager_id)
    if inception_from:
        where.append("f.inception_date>=?")
        params.append(inception_from)
    if inception_to:
        where.append("f.inception_date<=?")
        params.append(inception_to)
    if q:
        where.append("(f.fund_code LIKE ? OR f.fund_name LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    fund_rows = rows(conn.execute(
        f"""SELECT f.fund_id, f.fund_code, f.fund_name, f.category_code, f.sub_category, f.manager_id,
                   f.manager_name, f.inception_date, f.region, f.is_index, f.is_money_market,
                   m.aum_yi, m.shares_yi, m.inflow_yi
            FROM dim_fund f
            LEFT JOIN (SELECT fund_id, SUM(aum_yi) aum_yi, SUM(shares_yi) shares_yi, SUM(net_inflow_yi) inflow_yi
                       FROM fact_fund_monthly WHERE version_id=? AND stat_date=? GROUP BY fund_id) m ON m.fund_id=f.fund_id
            WHERE {' AND '.join(where)}""", [vid, fund_date or stat_date, *params]))
    if not fund_rows:
        return dict(total=0, page=page, size=size, items=[], stat_date=fund_date or stat_date, distinct_managers=0)
    share_ids = [primary[r["fund_id"]]["share_id"] for r in fund_rows if r["fund_id"] in primary]
    perf_map, fee_map = {}, {}
    if share_ids:
        ph = ",".join("?" * len(share_ids))
        for p in rows(conn.execute(
                f"SELECT * FROM fact_fund_perf WHERE version_id=? AND stat_date=? AND share_id IN ({ph})",
                (vid, stat_date, *share_ids))):
            perf_map[p["share_id"]] = p
        for s in rows(conn.execute(
                f"SELECT * FROM dim_share_class WHERE version_id=? AND share_id IN ({ph})", (vid, *share_ids))):
            fee_map[s["share_id"]] = s
    items = []
    for r in fund_rows:
        sh = primary.get(r["fund_id"], {})
        perf = perf_map.get(sh.get("share_id", ""), {})
        fee = fee_map.get(sh.get("share_id", ""), {})
        items.append(dict(
            fund_id=r["fund_id"], fund_code=r["fund_code"], fund_name=r["fund_name"],
            category_code=r["category_code"], category_name=r.get("category_name") or CAT_NAME.get(r["category_code"], r["category_code"]),
            sub_category=r["sub_category"], manager_id=r["manager_id"], manager_name=r["manager_name"],
            inception_date=r["inception_date"], region=r["region"], is_index=bool(r["is_index"]),
            aum_yi=round(r["aum_yi"] or 0, 2) if r["aum_yi"] is not None else None,
            shares_yi=round(r["shares_yi"] or 0, 2) if r["shares_yi"] is not None else None,
            net_inflow_yi=round(r["inflow_yi"] or 0, 2) if r["inflow_yi"] is not None else None,
            share_id=sh.get("share_id"), share_code=sh.get("share_code"), share_class=sh.get("share_class"),
            mgmt_fee=fee.get("mgmt_fee"), custody_fee=fee.get("custody_fee"),
            sales_service_fee=fee.get("sales_service_fee"), subscription_fee=fee.get("subscription_fee"),
            total_fee_pct=round((fee.get("mgmt_fee") or 0) + (fee.get("custody_fee") or 0) +
                                (fee.get("sales_service_fee") or 0), 3) if fee else None,
            ret_1m=perf.get("ret_1m"), ret_3m=perf.get("ret_3m"), ret_6m=perf.get("ret_6m"),
            ret_1y=perf.get("ret_1y"), ret_ytd=perf.get("ret_ytd"),
            ann_vol_1y=perf.get("ann_vol_1y"), max_drawdown_1y=perf.get("max_drawdown_1y"),
            peer_group=perf.get("peer_group"), peer_rank=perf.get("peer_rank"),
            peer_count=perf.get("peer_count"), peer_percentile=perf.get("peer_percentile"),
            detail=f"/funds/{r['fund_id']}",
        ))
    keymap = {"aum_yi": "aum_yi", "ret_1y": "ret_1y", "ret_ytd": "ret_ytd", "mgmt_fee": "mgmt_fee",
              "inception_date": "inception_date", "fund_name": "fund_name", "net_inflow_yi": "net_inflow_yi",
              "ret_3m": "ret_3m", "peer_percentile": "peer_percentile"}
    key = keymap.get(sort, "aum_yi")
    reverse = order != "asc"

    def sk(x):
        v = x.get(key)
        if v is None:
            return float("-inf") if reverse else float("inf")
        return v

    items.sort(key=sk, reverse=reverse)
    total = len(items)
    start = max(page - 1, 0) * size
    return dict(total=total, page=page, size=size, stat_date=fund_date or stat_date,
                distinct_managers=len({i["manager_id"] for i in items}),
                items=items[start:start + size],
                caliber="列表为产品明细样本口径；业绩为该产品代表份额（优先A类）截至统计期末的复权净值区间收益。")


def fund_detail(conn: sqlite3.Connection, vid: str, fund_id: str, stat_date: str | None = None) -> dict | None:
    stat_date = stat_date or latest_stat_date(conn, vid)
    f = one(conn.execute("SELECT * FROM dim_fund WHERE version_id=? AND fund_id=?", (vid, fund_id)))
    if not f:
        return None
    shares = rows(conn.execute(
        "SELECT * FROM dim_share_class WHERE version_id=? AND fund_id=? ORDER BY share_class", (vid, fund_id)))
    share_ids = [s["share_id"] for s in shares]
    scale = rows(conn.execute(
        "SELECT stat_date, SUM(aum_yi) aum_yi, SUM(shares_yi) shares_yi, SUM(net_inflow_yi) inflow "
        "FROM fact_fund_monthly WHERE version_id=? AND fund_id=? GROUP BY stat_date ORDER BY stat_date",
        (vid, fund_id)))
    by_share = {}
    if share_ids:
        ph = ",".join("?" * len(share_ids))
        for r in rows(conn.execute(
                f"SELECT stat_date, share_id, aum_yi, shares_yi FROM fact_fund_monthly "
                f"WHERE version_id=? AND share_id IN ({ph}) ORDER BY stat_date", (vid, *share_ids))):
            by_share.setdefault(r["share_id"], []).append(
                dict(stat_date=r["stat_date"], aum_yi=round(r["aum_yi"], 2), shares_yi=round(r["shares_yi"], 2)))
    perf_map = {}
    if share_ids:
        ph = ",".join("?" * len(share_ids))
        for p in rows(conn.execute(
                f"SELECT * FROM fact_fund_perf WHERE version_id=? AND stat_date=? AND share_id IN ({ph})",
                (vid, stat_date, *share_ids))):
            perf_map[p["share_id"]] = p
    primary = next((s for s in shares if s["share_class"] == "A"), shares[0] if shares else None)
    nav = []
    if primary:
        nav = rows(conn.execute(
            "SELECT nav_date, nav_accum FROM fact_fund_nav WHERE version_id=? AND share_id=? "
            "AND nav_date<=? ORDER BY nav_date", (vid, primary["share_id"], stat_date)))
    peers = rows(conn.execute(
        "SELECT r.fund_id, f.fund_name, r.ret_1y, r.peer_rank, r.peer_count, m.aum_yi "
        "FROM fact_fund_perf r JOIN dim_fund f ON f.version_id=r.version_id AND f.fund_id=r.fund_id "
        "LEFT JOIN (SELECT fund_id, SUM(aum_yi) aum_yi FROM fact_fund_monthly WHERE version_id=? AND stat_date=? "
        "GROUP BY fund_id) m ON m.fund_id=r.fund_id "
        "WHERE r.version_id=? AND r.stat_date=? AND r.peer_group=? AND r.share_id IN "
        "(SELECT share_id FROM dim_share_class WHERE version_id=? AND share_class='A') "
        "ORDER BY r.ret_1y DESC LIMIT 10",
        (vid, stat_date, vid, stat_date, perf_map.get(primary["share_id"], {}).get("peer_group"), vid)))
    issue = one(conn.execute(
        "SELECT * FROM fact_issue WHERE version_id=? AND fund_id=? ORDER BY issue_start DESC LIMIT 1",
        (vid, fund_id)))
    return dict(
        fund=dict(fund_id=f["fund_id"], fund_code=f["fund_code"], fund_name=f["fund_name"],
                  category_code=f["category_code"], category_name=CAT_NAME.get(f["category_code"], f["category_code"]),
                  sub_category=f["sub_category"], manager_id=f["manager_id"], manager_name=f["manager_name"],
                  inception_date=f["inception_date"], region=f["region"], is_index=bool(f["is_index"]),
                  is_money_market=bool(f["is_money_market"]), status=f["status"]),
        stat_date=stat_date,
        shares=[dict(share_id=s["share_id"], share_code=s["share_code"], share_name=s["share_name"],
                     share_class=s["share_class"], mgmt_fee=s["mgmt_fee"], custody_fee=s["custody_fee"],
                     sales_service_fee=s["sales_service_fee"], subscription_fee=s["subscription_fee"],
                     redemption_fee=s["redemption_fee"],
                     aum_yi=round((by_share.get(s["share_id"]) or [{}])[-1].get("aum_yi") or 0, 2),
                     perf=perf_map.get(s["share_id"], {})) for s in shares],
        scale_history=[dict(stat_date=r["stat_date"], aum_yi=round(r["aum_yi"], 2),
                            shares_yi=round(r["shares_yi"], 2), inflow=round(r["inflow"] or 0, 4)) for r in scale],
        share_scale=by_share,
        primary_share=dict(primary) if primary else None,
        perf=perf_map.get(primary["share_id"], {}) if primary else {},
        nav=[dict(nav_date=n["nav_date"], nav_accum=n["nav_accum"]) for n in nav],
        peers=peers,
        issue=dict(issue) if issue else None,
        caliber=dict(
            scale="产品规模=各份额规模加总；净申购为按份额变动×期初复权净值估算，非官方披露资金流。",
            perf=f"区间收益口径：复权累计净值，截至 {stat_date}；同类=同一二级分类。",
            fee="费率为年化管理费/托管费/销售服务费，申购赎回费为单次费率（%）。",
        ),
    )


def issue_list(conn: sqlite3.Connection, vid: str, days: int = 90, category: str = "",
               manager_id: str = "", stat_date: str | None = None, scope: str = "market") -> dict:
    """发行/成立：默认全市场公开列表；scope='sample' 走产品明细样本。"""
    if scope == "sample":
        return _issue_list_sample(conn, vid, days, category, manager_id, stat_date)
    return _issue_list_market(conn, vid, days, category, manager_id, stat_date)


def _issue_list_sample(conn: sqlite3.Connection, vid: str, days: int = 90, category: str = "",
                       manager_id: str = "", stat_date: str | None = None) -> dict:
    stat_date = stat_date or latest_stat_date(conn, vid)
    where = ["i.version_id=?"]
    params: list[Any] = [vid]
    if category and category != "all":
        where.append("f.category_code=?")
        params.append(category)
    if manager_id:
        where.append("f.manager_id=?")
        params.append(manager_id)
    data = rows(conn.execute(
        f"""SELECT i.*, f.fund_name, f.category_code, f.manager_name, f.inception_date
            FROM fact_issue i JOIN dim_fund f ON f.version_id=i.version_id AND f.fund_id=i.fund_id
            WHERE {' AND '.join(where)}
            AND i.issue_start <= ? AND (i.issue_start >= date(?, ?) OR i.status='发行中')
            ORDER BY i.issue_start DESC""", (*params, stat_date, stat_date, f"-{int(days)} days")))
    for d in data:
        d["category_name"] = CAT_NAME.get(d["category_code"], d["category_code"])
        d["raised_amount_yi"] = round(d["raised_amount_yi"] or 0, 2)
    issued = [d for d in data if d["status"] == "发行中" or (d["establish_date"] is None)]
    established = [d for d in data if d["establish_date"]]
    trend = rows(conn.execute(
        "SELECT substr(i.issue_start,1,7) AS month, COUNT(*) AS issue_count "
        "FROM fact_issue i JOIN dim_fund f ON f.version_id=i.version_id AND f.fund_id=i.fund_id "
        f"WHERE {' AND '.join(where)} AND i.issue_start <= ? "
        "AND substr(i.issue_start,1,7) >= substr(date(?, '-12 months'),1,7) "
        "GROUP BY month ORDER BY month", (*params, stat_date, stat_date)))
    estab_trend = rows(conn.execute(
        "SELECT substr(i.establish_date,1,7) AS month, COUNT(*) AS establish_count, "
        "ROUND(SUM(i.raised_amount_yi),2) AS raised_yi "
        "FROM fact_issue i JOIN dim_fund f ON f.version_id=i.version_id AND f.fund_id=i.fund_id "
        f"WHERE {' AND '.join(where)} AND i.establish_date IS NOT NULL AND i.establish_date <= ? "
        "AND substr(i.establish_date,1,7) >= substr(date(?, '-12 months'),1,7) "
        "GROUP BY month ORDER BY month", (*params, stat_date, stat_date)))
    mix = {}
    for d in established:
        mix[d["category_code"]] = mix.get(d["category_code"], 0) + 1
    return dict(stat_date=stat_date, days=days, scope="sample",
                issued=issued, established=established,
                trend_issue=trend, trend_establish=estab_trend,
                category_mix=[dict(category_code=k, category_name=CAT_NAME.get(k, k), count=v)
                              for k, v in sorted(mix.items(), key=lambda x: -x[1])],
                manager_ranking=_issue_manager_rank(established),
                note="发行=进入募集期；成立=募集结束并公告成立。两者日期不同，不可混用；仅覆盖产品明细跟踪样本，不代表全市场新发数量。")


def _market_issue_rows(conn: sqlite3.Connection, vid: str, stat_date: str, category: str = "",
                       manager_id: str = "", lookback_months: int = 13) -> list[dict]:
    """读取全市场新发列表并按主产品去重；供事件列表与发行专题共用。"""
    where = ["m.version_id=?", "m.issue_start IS NOT NULL", "m.issue_start <= ?"]
    params: list[Any] = [vid, stat_date]
    if category and category != "all":
        where.append("m.category_code=?")
        params.append(category)
    if manager_id:
        mgr = one(conn.execute("SELECT manager_name FROM dim_manager WHERE version_id=? AND manager_id=?",
                               (vid, manager_id)))
        if mgr and mgr.get("manager_name"):
            where.append("m.manager_name=?")
            params.append(mgr["manager_name"])
        else:
            where.append("1=0")
    base_where = " AND ".join(where)
    all_rows = rows(conn.execute(
        f"""SELECT m.* FROM fact_issue_market m
            WHERE {base_where}
            AND m.issue_start >= date(?, ?)
            ORDER BY m.issue_start DESC, m.fund_code""",
        (*params, stat_date, f"-{int(lookback_months)} months")))
    best: dict[str, dict] = {}
    for d in all_rows:
        k = d.get("group_key") or f"{d.get('manager_name') or ''}|{d.get('fund_name') or d.get('fund_code')}"
        cur = best.get(k)
        if cur is None:
            best[k] = d
            continue
        better = (
            (d.get("establish_date") is not None, d.get("raised_amount_yi") is not None,
             -int(d.get("fund_code") or 0))
            > (cur.get("establish_date") is not None, cur.get("raised_amount_yi") is not None,
               -int(cur.get("fund_code") or 0))
        )
        if better:
            best[k] = d
    deduped = sorted(best.values(), key=lambda x: (x.get("issue_start") or "", x.get("fund_code") or ""), reverse=True)
    for d in deduped:
        d["category_name"] = CAT_NAME.get(d["category_code"], d["category_text"] or d["category_code"] or "未分类")
        d["fund_id"] = None
        d["raised_amount_yi"] = round(d["raised_amount_yi"], 4) if d.get("raised_amount_yi") is not None else None
    return deduped


def _issue_list_market(conn: sqlite3.Connection, vid: str, days: int = 90, category: str = "",
                       manager_id: str = "", stat_date: str | None = None) -> dict:
    """全市场公开新发列表口径；不依赖 dim_fund 外键，单独表存储。"""
    stat_date = stat_date or latest_stat_date(conn, vid)
    if not _table_exists(conn, "fact_issue_market"):
        return dict(stat_date=stat_date, days=days, scope="market", issued=[], established=[],
                    trend_issue=[], trend_establish=[], category_mix=[], manager_ranking=[],
                    note="当前数据尚未构建全市场新发表，请执行一次真实数据采集；样本口径可切换到产品样本。")
    deduped = _market_issue_rows(conn, vid, stat_date, category, manager_id, lookback_months=13)
    cutoff = (pd.Timestamp(stat_date) - pd.Timedelta(days=int(days))).strftime("%Y-%m-%d")
    data = [dict(d) for d in deduped if (d.get("issue_start") or "") >= cutoff]
    # 发行按募集起始日归窗；成立按公告成立日归窗，避免“上月发行、本月成立”被漏掉
    issued = [d for d in deduped if d["status"] == "发行中"]
    established = [d for d in deduped if d.get("establish_date")
                   and cutoff <= d["establish_date"] <= stat_date]
    trend: dict[str, int] = {}
    for d in deduped:
        if d.get("issue_start"):
            trend[d["issue_start"][:7]] = trend.get(d["issue_start"][:7], 0) + 1
    estab_trend: dict[str, dict] = {}
    for d in deduped:
        if d.get("establish_date") and d["establish_date"] <= stat_date:
            m = d["establish_date"][:7]
            a = estab_trend.setdefault(m, dict(month=m, establish_count=0, raised_yi=0.0))
            a["establish_count"] += 1
            a["raised_yi"] += d.get("raised_amount_yi") or 0
    mix: dict[str, int] = {}
    for d in established:
        mix[d["category_code"]] = mix.get(d["category_code"], 0) + 1
    agg: dict[str, dict] = {}
    for d in established:
        k = d.get("manager_name") or "未披露管理人"
        a = agg.setdefault(k, dict(manager_id=None, manager_name=k, count=0, raised_yi=0.0))
        a["count"] += 1
        a["raised_yi"] += d.get("raised_amount_yi") or 0
    manager_ranking = sorted(agg.values(), key=lambda x: (-x["count"], -x["raised_yi"]))[:10]
    for x in manager_ranking:
        x["raised_yi"] = round(x["raised_yi"], 2)
    return dict(stat_date=stat_date, days=days, scope="market",
                issued=issued, established=established,
                trend_issue=[dict(month=k, issue_count=v) for k, v in sorted(trend.items())],
                trend_establish=[dict(month=k, establish_count=v["establish_count"], raised_yi=round(v["raised_yi"], 2))
                                 for k, v in sorted(estab_trend.items())],
                category_mix=[dict(category_code=k, category_name=CAT_NAME.get(k, k), count=v)
                              for k, v in sorted(mix.items(), key=lambda x: -x[1])],
                manager_ranking=manager_ranking,
                note="全市场公开新发列表，来源东方财富天天基金；按主产品去重（A/C 份额合并计数），募集份额取该组披露值。该口径不是 AMAC 官方统计，也不等同于产品明细样本。")


def issue_analysis(conn: sqlite3.Connection, vid: str, months: int = 24, stat_date: str | None = None,
                   category: str = "", manager_id: str = "") -> dict:
    """发行市场专题：节奏、结构、集中度与头部产品。市场公开列表口径。"""
    stat_date = stat_date or latest_stat_date(conn, vid)
    months = max(12, min(int(months), 36))
    if not _table_exists(conn, "fact_issue_market"):
        return dict(stat_date=stat_date, months=months, scope="market", monthly=[],
                    category_summary=[], top_products=[], top_managers=[],
                    summary={}, concentration={}, note="当前数据尚未构建全市场新发表。")
    deduped = _market_issue_rows(conn, vid, stat_date, category, manager_id,
                                 lookback_months=max(37, months + 13))
    if not deduped:
        return dict(stat_date=stat_date, months=months, scope="market", monthly=[],
                    category_monthly=[], category_summary=[], top_products=[], top_managers=[],
                    summary={}, concentration={}, note="当前数据或筛选条件下没有全市场新发数据；样例数据不含该表数据。")
    end = pd.Timestamp(stat_date)
    periods = list(pd.period_range(end=end, periods=months, freq="M"))
    cur_periods = set(str(p) for p in pd.period_range(end=end, periods=12, freq="M"))
    prev_periods = set(str(p) for p in pd.period_range(end=end, periods=24, freq="M")[:12])

    monthly: dict[str, dict] = {str(p): dict(month=str(p), issue_count=0, establish_count=0, raised_yi=0.0)
                                for p in periods}
    cat_monthly: dict[tuple[str, str], dict] = {}
    for d in deduped:
        im = (d.get("issue_start") or "")[:7]
        if im in monthly:
            monthly[im]["issue_count"] += 1
        em = (d.get("establish_date") or "")[:7]
        if em in monthly:
            r = d.get("raised_amount_yi") or 0
            monthly[em]["establish_count"] += 1
            monthly[em]["raised_yi"] += r
            key = (em, d.get("category_code") or "OTHER")
            a = cat_monthly.setdefault(key, dict(month=em, category_code=key[1],
                                                 category_name=d.get("category_name") or "未分类",
                                                 establish_count=0, raised_yi=0.0))
            a["establish_count"] += 1
            a["raised_yi"] += r

    cur = [d for d in deduped if (d.get("establish_date") or "")[:7] in cur_periods]
    prev = [d for d in deduped if (d.get("establish_date") or "")[:7] in prev_periods]

    def total(rows: list[dict], key: str = "raised_amount_yi") -> float:
        return round(sum((d.get(key) or 0) for d in rows), 2)

    def yoy(cur_v: float, prev_v: float):
        return round((cur_v / prev_v - 1) * 100, 2) if prev_v else None

    cat_agg: dict[str, dict] = {}
    mgr_agg: dict[str, dict] = {}
    for d in cur:
        c = d.get("category_code") or "OTHER"
        a = cat_agg.setdefault(c, dict(category_code=c, category_name=d.get("category_name") or c,
                                       count=0, raised_yi=0.0))
        a["count"] += 1
        a["raised_yi"] += d.get("raised_amount_yi") or 0
        k = d.get("manager_name") or "未披露管理人"
        m = mgr_agg.setdefault(k, dict(manager_name=k, count=0, raised_yi=0.0))
        m["count"] += 1
        m["raised_yi"] += d.get("raised_amount_yi") or 0
    raised_total = sum((d.get("raised_amount_yi") or 0) for d in cur)
    cat_summary = sorted(cat_agg.values(), key=lambda x: (-x["raised_yi"], -x["count"]))
    for x in cat_summary:
        x["raised_yi"] = round(x["raised_yi"], 2)
        x["share_pct"] = round(x["raised_yi"] / raised_total * 100, 2) if raised_total else None
    mgr_sorted = sorted(mgr_agg.values(), key=lambda x: (-x["raised_yi"], -x["count"]))
    top_managers = [dict(x) for x in mgr_sorted[:10]]
    for x in top_managers:
        x["raised_yi"] = round(x["raised_yi"], 2)
        x["share_pct"] = round(x["raised_yi"] / raised_total * 100, 2) if raised_total else None
    shares = [((x["raised_yi"] / raised_total) if raised_total else 0) for x in mgr_sorted]
    concentration = dict(
        manager_count=len(mgr_sorted),
        top5_share_pct=round(sum(shares[:5]) * 100, 2) if raised_total else None,
        top10_share_pct=round(sum(shares[:10]) * 100, 2) if raised_total else None,
        hhi=round(sum(s * s for s in shares) * 10000, 1) if raised_total else None,
    )
    top_products = sorted([d for d in cur if (d.get("raised_amount_yi") or 0) > 0],
                          key=lambda x: -(x.get("raised_amount_yi") or 0))[:10]
    top_products = [dict(fund_code=d.get("fund_code"), fund_name=d.get("fund_name"),
                         manager_name=d.get("manager_name"), category_name=d.get("category_name"),
                         establish_date=d.get("establish_date"), raised_amount_yi=round(d.get("raised_amount_yi") or 0, 2))
                    for d in top_products]
    cur_months = [monthly[str(p)] for p in periods]
    for m in cur_months:
        m["raised_yi"] = round(m["raised_yi"], 2)
        m["avg_raised_yi"] = round(m["raised_yi"] / m["establish_count"], 2) if m["establish_count"] else None
    peak = max([m for m in cur_months[-12:]], key=lambda x: x["establish_count"], default=None)
    summary = dict(
        issue_count=sum(m["issue_count"] for m in cur_months[-12:]),
        establish_count=len(cur),
        raised_yi=round(raised_total, 2),
        avg_raised_yi=round(raised_total / len(cur), 2) if cur else None,
        prev_establish_count=len(prev),
        prev_raised_yi=total(prev),
        establish_count_yoy_pct=yoy(len(cur), len(prev)),
        raised_yi_yoy_pct=yoy(raised_total, total(prev)),
        peak_month=peak["month"] if peak else None,
        peak_count=peak["establish_count"] if peak else None,
    )
    cat_monthly_rows = sorted(cat_monthly.values(), key=lambda x: (x["month"], x["category_code"]))
    for x in cat_monthly_rows:
        x["raised_yi"] = round(x["raised_yi"], 2)
    return dict(stat_date=stat_date, months=months, scope="market",
                monthly=cur_months, category_monthly=cat_monthly_rows,
                category_summary=cat_summary, top_products=top_products,
                top_managers=top_managers, concentration=concentration, summary=summary,
                note="发行专题基于全市场公开新发列表，按主产品去重；同比为近 12 个月 vs 前 12 个月，集中度按管理人募集规模计算。不是 AMAC 官方统计，也不等同于产品样本。")


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def _issue_manager_rank(established: list[dict]) -> list[dict]:
    agg: dict[str, dict] = {}
    for d in established:
        k = d["manager_id"]
        a = agg.setdefault(k, dict(manager_id=k, manager_name=d["manager_name"], count=0, raised_yi=0.0))
        a["count"] += 1
        a["raised_yi"] += d["raised_amount_yi"] or 0
    out = sorted(agg.values(), key=lambda x: (-x["count"], -x["raised_yi"]))[:10]
    for o in out:
        o["raised_yi"] = round(o["raised_yi"], 2)
    return out


def manager_detail(conn: sqlite3.Connection, vid: str, manager_id: str, stat_date: str | None = None) -> dict | None:
    stat_date = stat_date or latest_stat_date(conn, vid)
    m = one(conn.execute("SELECT * FROM dim_manager WHERE version_id=? AND manager_id=?", (vid, manager_id)))
    if not m:
        return None
    rank_date = latest_rank_date(conn, vid, stat_date)
    cur = one(conn.execute("SELECT * FROM fact_manager_rank WHERE version_id=? AND stat_date=? AND manager_id=?",
                           (vid, rank_date, manager_id))) if rank_date else None or {}
    fund_date = latest_fund_stat_date(conn, vid, stat_date)
    mix_date = rank_date or stat_date
    hist = rows(conn.execute(
        "SELECT stat_date, aum_yi, non_money_aum_yi, fund_count, rank, market_share_pct FROM fact_manager_rank "
        "WHERE version_id=? AND manager_id=? ORDER BY stat_date", (vid, manager_id)))
    mix = rows(conn.execute(
        "SELECT category_code, aum_yi, fund_count FROM fact_manager_category_mix "
        "WHERE version_id=? AND stat_date=? AND manager_id=?", (vid, mix_date, manager_id)))
    for x in mix:
        x["category_name"] = CAT_NAME.get(x["category_code"], x["category_code"])
        x["aum_yi"] = round(x["aum_yi"], 2)
    funds = fund_list(conn, vid, fund_date or stat_date, manager_id=manager_id, sort="aum_yi", size=200)["items"]
    issues = conn.execute(
        "SELECT COUNT(*) c FROM fact_issue WHERE version_id=? AND manager_id=? AND establish_date IS NOT NULL "
        "AND establish_date >= date(?, '-12 months')", (vid, manager_id, stat_date)).fetchone()["c"]
    fees = [f["total_fee_pct"] for f in funds if f.get("total_fee_pct") is not None]
    rets = [f["ret_1y"] for f in funds if f.get("ret_1y") is not None]
    return dict(
        manager=dict(m, established_date=str(m["established_date"]) if m["established_date"] else None),
        stat_date=fund_date or stat_date,
        rank=dict(cur) if cur else None,
        history=[dict(stat_date=h["stat_date"], aum_yi=round(h["aum_yi"], 2),
                      non_money_aum_yi=round(h["non_money_aum_yi"], 2), fund_count=h["fund_count"],
                      rank=h["rank"], market_share_pct=round(h["market_share_pct"], 2)) for h in hist],
        category_mix=mix,
        funds=funds[:50],
        fund_count=len(funds),
        new_funds_12m=int(issues),
        avg_total_fee_pct=round(sum(fees) / len(fees), 3) if fees else None,
        avg_ret_1y=round(sum(rets) / len(rets), 2) if rets else None,
        note="管理人指标基于产品明细样本口径，样本外产品未计入。",
    )


def compare_funds(conn: sqlite3.Connection, vid: str, fund_ids: list[str], start: str = "",
                  end: str = "", stat_date: str | None = None) -> dict:
    stat_date = stat_date or latest_stat_date(conn, vid)
    primary = _primary_shares(conn, vid)
    items, series = [], []
    for fid in fund_ids[:5]:
        d = fund_detail(conn, vid, fid, stat_date)
        if not d:
            continue
        sh = d["primary_share"]
        nav_rows = d["nav"]
        if start:
            nav_rows = [n for n in nav_rows if n["nav_date"] >= start]
        if end:
            nav_rows = [n for n in nav_rows if n["nav_date"] <= end]
        base = nav_rows[0]["nav_accum"] if nav_rows else None
        series.append(dict(
            fund_id=fid, fund_name=d["fund"]["fund_name"],
            points=[dict(nav_date=n["nav_date"], index=round(n["nav_accum"] / base * 100, 2) if base else None,
                         nav_accum=n["nav_accum"]) for n in nav_rows]))
        perf = d["perf"]
        p0 = nav_rows[0]["nav_accum"] if nav_rows else None
        p1 = nav_rows[-1]["nav_accum"] if nav_rows else None
        items.append(dict(
            fund_id=fid, fund_code=d["fund"]["fund_code"], fund_name=d["fund"]["fund_name"],
            category_code=d["fund"]["category_code"], category_name=d["fund"]["category_name"],
            sub_category=d["fund"]["sub_category"], manager_name=d["fund"]["manager_name"],
            inception_date=d["fund"]["inception_date"], share_code=sh["share_code"] if sh else None,
            aum_yi=round((d["scale_history"][-1]["aum_yi"] if d["scale_history"] else 0), 2),
            mgmt_fee=sh["mgmt_fee"] if sh else None, custody_fee=sh["custody_fee"] if sh else None,
            sales_service_fee=sh["sales_service_fee"] if sh else None,
            total_fee_pct=round(sum(x for x in [sh["mgmt_fee"], sh["custody_fee"], sh["sales_service_fee"]] if x), 3) if sh else None,
            ret_1m=perf.get("ret_1m"), ret_3m=perf.get("ret_3m"), ret_6m=perf.get("ret_6m"),
            ret_1y=perf.get("ret_1y"), ret_ytd=perf.get("ret_ytd"),
            ann_vol_1y=perf.get("ann_vol_1y"), max_drawdown_1y=perf.get("max_drawdown_1y"),
            peer_group=perf.get("peer_group"), peer_rank=perf.get("peer_rank"),
            peer_count=perf.get("peer_count"), peer_percentile=perf.get("peer_percentile"),
            range_ret=round((p1 / p0 - 1) * 100, 2) if p0 else None,
            range_start=nav_rows[0]["nav_date"] if nav_rows else None,
            range_end=nav_rows[-1]["nav_date"] if nav_rows else None,
        ))
    cats = {i["category_code"] for i in items}
    peer_groups = {i["sub_category"] for i in items}
    warnings = []
    if len(cats) > 1:
        warnings.append("所选产品跨越不同一级分类，收益率/波动率不可直接排名比较，仅作要素对照。")
    if len(peer_groups) > 1:
        warnings.append("所选产品分属不同二级分类，同类排名口径不一致，已标注但不应据此排序。")
    return dict(stat_date=stat_date, start=start or (series[0]["points"][0]["nav_date"] if series and series[0]["points"] else None),
                end=end or (series[0]["points"][-1]["nav_date"] if series and series[0]["points"] else None),
                items=items, series=series, warnings=warnings,
                comparable=len(cats) == 1 and len(peer_groups) == 1,
                caliber="区间收益统一使用复权累计净值、同一区间与同一截止日；跨分类对比仅比较要素，不排名。")


def compare_managers(conn: sqlite3.Connection, vid: str, manager_ids: list[str], stat_date: str | None = None) -> dict:
    stat_date = stat_date or latest_stat_date(conn, vid)
    items = []
    for mid in manager_ids[:5]:
        d = manager_detail(conn, vid, mid, stat_date)
        if not d:
            continue
        mix = {x["category_code"]: x["aum_yi"] for x in d["category_mix"]}
        items.append(dict(
            manager_id=mid, manager_name=d["manager"]["manager_name"],
            aum_yi=round(d["rank"]["aum_yi"], 2) if d["rank"] else None,
            non_money_aum_yi=round(d["rank"]["non_money_aum_yi"], 2) if d["rank"] else None,
            fund_count=d["fund_count"], rank=d["rank"]["rank"] if d["rank"] else None,
            market_share_pct=round(d["rank"]["market_share_pct"], 2) if d["rank"] else None,
            new_funds_12m=d["new_funds_12m"], avg_total_fee_pct=d["avg_total_fee_pct"],
            avg_ret_1y=d["avg_ret_1y"],
            category_mix=mix,
        ))
    cats = [c["category_code"] for c in rows(conn.execute(
        "SELECT category_code FROM dim_category WHERE version_id=? AND level=1 ORDER BY rowid", (vid,)))]
    return dict(stat_date=stat_date, items=items,
                categories=[dict(category_code=c, category_name=CAT_NAME.get(c, c)) for c in cats],
                note="管理人规模为样本口径；平均费率为旗下样本产品代表份额合计费率均值；平均收益为1年区间收益等权平均，仅供参考。")


def market_flow(conn: sqlite3.Connection, vid: str, stat_date: str | None = None,
                months: int = 12) -> dict:
    """资金流（估算净申购）：按份额变动 × 期初复权净值，样本口径。

    说明：这是“规模变动分解”的近似，不等于官方披露的申购赎回净额；
    货币基金规模受“份额=金额”特性影响，另行列示以免误读。
    """
    stat_date = latest_fund_stat_date(conn, vid, stat_date or latest_stat_date(conn, vid))
    dates = [d["stat_date"] for d in rows(conn.execute(
        "SELECT DISTINCT stat_date FROM fact_fund_monthly WHERE version_id=? AND stat_date<=? "
        "AND stat_date>=date(?, ?) ORDER BY stat_date",
        (vid, stat_date, stat_date, f"-{max(1, months)} months")))]
    if not dates:
        return dict(items=[], series=[], total_yi=0, period=None)
    ph = ",".join("?" * len(dates))
    data = rows(conn.execute(
        f"SELECT m.stat_date, f.category_code, SUM(m.net_inflow_yi) inflow_yi, SUM(m.aum_yi) aum_yi "
        f"FROM fact_fund_monthly m JOIN dim_fund f ON f.version_id=m.version_id AND f.fund_id=m.fund_id "
        f"WHERE m.version_id=? AND m.stat_date IN ({ph}) GROUP BY m.stat_date, f.category_code "
        f"ORDER BY m.stat_date", (vid, *dates)))
    series: dict[str, list] = {}
    for r in data:
        series.setdefault(r["category_code"], []).append(
            dict(stat_date=r["stat_date"], inflow_yi=round(r["inflow_yi"] or 0, 2)))
    total_by_cat: dict[str, float] = {}
    for r in data:
        total_by_cat[r["category_code"]] = total_by_cat.get(r["category_code"], 0) + (r["inflow_yi"] or 0)
    items = [dict(category_code=k, category_name=CAT_NAME.get(k, k), inflow_yi=round(v, 2),
                  series=series.get(k, []))
             for k, v in sorted(total_by_cat.items(), key=lambda x: -x[1])]
    freq = "quarter" if conn.execute(
        "SELECT COUNT(*) c FROM fact_fund_monthly WHERE version_id=? AND period_type='quarter'",
        (vid,)).fetchone()["c"] else "month"
    return dict(period=dict(start=dates[0], end=dates[-1]), items=items,
                total_yi=round(sum(total_by_cat.values()), 2), frequency=freq,
                caliber="估算净申购优先使用季度申购/赎回份额 × 期末单位净值；源缺失时回退份额变动 × 期初复权净值。"
                        "基于产品明细样本，非官方申购赎回数据，货币基金请单独解读。")
