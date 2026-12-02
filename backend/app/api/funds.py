"""产品研究 / 管理人 / 同业对比路由。"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query

from app.database import connect, resolve_version
from app.services import query as q

router = APIRouter(prefix="/api", tags=["funds"])


def db():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def vid(conn: sqlite3.Connection, version: str | None) -> str:
    return resolve_version(conn, version)


@router.get("/funds")
def list_funds(q_: str = Query("", alias="q"), category: str = "", manager_id: str = "",
               inception_from: str = "", inception_to: str = "", sort: str = "aum_yi",
               order: str = "desc", page: int = 1, size: int = 20, stat_date: str | None = None,
               version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    return q.fund_list(conn, vid(conn, version), stat_date, q_, category, manager_id,
                       inception_from, inception_to, sort, order, page, size)


@router.get("/funds/{fund_id}")
def get_fund(fund_id: str, stat_date: str | None = None, version: str | None = None,
             conn: sqlite3.Connection = Depends(db)):
    data = q.fund_detail(conn, vid(conn, version), fund_id, stat_date)
    if not data:
        raise HTTPException(404, "基金不存在于当前数据")
    return data


@router.get("/funds/{fund_id}/nav")
def get_fund_nav(fund_id: str, start: str = "", end: str = "", share_id: str = "",
                 version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    v = vid(conn, version)
    detail = q.fund_detail(conn, v, fund_id)
    if not detail:
        raise HTTPException(404, "基金不存在于当前数据")
    share = share_id or (detail["primary_share"] or {}).get("share_id")
    sql = "SELECT nav_date, nav_accum FROM fact_fund_nav WHERE version_id=? AND share_id=?"
    params = [v, share]
    if start:
        sql += " AND nav_date>=?"
        params.append(start)
    if end:
        sql += " AND nav_date<=?"
        params.append(end)
    sql += " ORDER BY nav_date"
    return dict(fund_id=fund_id, share_id=share,
                points=[dict(nav_date=r["nav_date"], nav_accum=r["nav_accum"]) for r in conn.execute(sql, params)],
                caliber="复权累计净值，频率为周（近两年）与月（更早），非实时行情。")


@router.get("/issues")
def get_issues(days: int = 90, category: str = "", manager_id: str = "", stat_date: str | None = None,
               scope: str = "market", version: str | None = None,
               conn: sqlite3.Connection = Depends(db)):
    return q.issue_list(conn, vid(conn, version), days, category, manager_id, stat_date,
                        scope=scope if scope in ("market", "sample") else "market")


@router.get("/issues/analysis")
def get_issue_analysis(months: int = 24, category: str = "", manager_id: str = "",
                       stat_date: str | None = None, version: str | None = None,
                       conn: sqlite3.Connection = Depends(db)):
    return q.issue_analysis(conn, vid(conn, version), months, stat_date, category, manager_id)


@router.get("/managers")
def list_managers(stat_date: str | None = None, sort: str = "non_money_aum_yi", limit: int = 20,
                  version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    v = vid(conn, version)
    data, meta_ = q.manager_ranking(conn, v, stat_date, sort, limit)
    all_managers = q.meta(conn, v)["managers"]
    return dict(items=data, meta=meta_, total=len(all_managers))


@router.get("/managers/{manager_id}")
def get_manager(manager_id: str, stat_date: str | None = None, version: str | None = None,
                conn: sqlite3.Connection = Depends(db)):
    data = q.manager_detail(conn, vid(conn, version), manager_id, stat_date)
    if not data:
        raise HTTPException(404, "管理人不存在于当前数据")
    return data


@router.get("/compare/funds")
def compare_funds(ids: str = "", start: str = "", end: str = "", stat_date: str | None = None,
                  version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    fund_ids = [x for x in ids.split(",") if x][:5]
    if len(fund_ids) < 1:
        raise HTTPException(400, "请至少选择 1 只基金")
    return q.compare_funds(conn, vid(conn, version), fund_ids, start, end, stat_date)


@router.get("/compare/managers")
def compare_managers(ids: str = "", stat_date: str | None = None, version: str | None = None,
                     conn: sqlite3.Connection = Depends(db)):
    manager_ids = [x for x in ids.split(",") if x][:5]
    if len(manager_ids) < 1:
        raise HTTPException(400, "请至少选择 1 家管理人")
    return q.compare_managers(conn, vid(conn, version), manager_ids, stat_date)


@router.get("/search/funds")
def search_funds(keyword: str = "", limit: int = 12, version: str | None = None,
                 conn: sqlite3.Connection = Depends(db)):
    v = vid(conn, version)
    data = q.fund_list(conn, v, None, q=keyword, sort="aum_yi", size=limit)["items"]
    return dict(items=[dict(fund_id=i["fund_id"], fund_code=i["fund_code"], fund_name=i["fund_name"],
                            category_name=i["category_name"], manager_name=i["manager_name"],
                            aum_yi=i["aum_yi"]) for i in data])
