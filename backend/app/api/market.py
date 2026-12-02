"""市场总览 / 专题分析路由。"""
from __future__ import annotations

import json
import sqlite3

from fastapi import APIRouter, Depends, Query

from app.database import connect, resolve_version
from app.services import query as q

router = APIRouter(prefix="/api", tags=["market"])


def db():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def vid(conn: sqlite3.Connection, version: str | None) -> str:
    return resolve_version(conn, version)


@router.get("/meta")
def get_meta(version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    return q.meta(conn, vid(conn, version))


@router.get("/market/overview")
def market_overview(stat_date: str | None = Query(None), months: int = 24,
                    version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    v = vid(conn, version)
    data = q.market_overview(conn, v, stat_date)
    if not data:
        return {"error": "无该期数据"}
    data["structure"] = q.market_structure(conn, v, data["stat_date"], "aum_yi")
    ranking, rank_meta = q.manager_ranking(conn, v, data["stat_date"], "non_money_aum_yi", 10)
    data["top_managers"] = ranking
    data["manager_meta"] = rank_meta
    data["trend"] = q.market_trends(conn, v, months, "all", data["stat_date"])
    return data


@router.get("/market/trends")
def market_trends(months: int = 12, category: str = "all", stat_date: str | None = None,
                  version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    return q.market_trends(conn, vid(conn, version), months, category, stat_date)


@router.get("/market/structure")
def market_structure(stat_date: str | None = None, metric: str = "aum_yi", version: str | None = None,
                     conn: sqlite3.Connection = Depends(db)):
    return q.market_structure(conn, vid(conn, version), stat_date, metric)


@router.get("/market/managers")
def market_managers(stat_date: str | None = None, sort: str = "non_money_aum_yi", limit: int = 10,
                    version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    v = vid(conn, version)
    data, meta_ = q.manager_ranking(conn, v, stat_date, sort, limit)
    return dict(items=data, meta=meta_)


@router.get("/market/dynamics")
def market_dynamics(stat_date: str | None = None, version: str | None = None,
                    conn: sqlite3.Connection = Depends(db)):
    return q.market_dynamics(conn, vid(conn, version), stat_date)


@router.get("/market/contribution")
def market_contribution(period_type: str = "ytd", stat_date: str | None = None,
                        version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    return q.category_contribution(conn, vid(conn, version), period_type, stat_date)


@router.get("/research/category-trend")
def category_trend(category: str = "EQUITY", months: int = 24, stat_date: str | None = None,
                   version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    v = vid(conn, version)
    trend = q.market_trends(conn, v, months, category, stat_date)
    sd = trend["range"]["end"]
    structure = q.market_structure(conn, v, sd, "aum_yi")
    item = next((i for i in structure["items"] if i["category_code"] == category), None)
    subs = [r for r in conn.execute(
        "SELECT fund_id, sub_category FROM dim_fund WHERE version_id=? AND category_code=?", (v, category))]
    sub_mix: dict[str, int] = {}
    for r in subs:
        sub_mix[r["sub_category"]] = sub_mix.get(r["sub_category"], 0) + 1
    return dict(category=category, structure_item=item, trend=trend,
                sub_category_mix=[dict(name=k, count=v2) for k, v2 in
                                  sorted(sub_mix.items(), key=lambda x: -x[1])],
                contribution=q.category_contribution(conn, v, "ytd", sd))


@router.get("/research/category-compare")
def category_compare(stat_date: str | None = None, months: int = 24, version: str | None = None,
                     conn: sqlite3.Connection = Depends(db)):
    v = vid(conn, version)
    sd = stat_date or q.latest_stat_date(conn, v)
    return dict(stat_date=sd,
                structure=q.market_structure(conn, v, sd, "aum_yi"),
                count_structure=q.market_structure(conn, v, sd, "fund_count"),
                contribution=q.category_contribution(conn, v, "ytd", sd),
                trend=q.market_trends(conn, v, months, "all", sd),
                flow=q.market_flow(conn, v, sd))


@router.get("/research/market-flow")
def market_flow(stat_date: str | None = None, months: int = 12, version: str | None = None,
                conn: sqlite3.Connection = Depends(db)):
    return q.market_flow(conn, vid(conn, version), stat_date, months)


@router.get("/research/insight")
def insight(scenario: str = "market", stat_date: str | None = None, category: str = "",
            period_type: str = "ytd", version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    v = vid(conn, version)
    from app.services.insight import build_insight
    return build_insight(conn, v, scenario, stat_date, category, period_type)
