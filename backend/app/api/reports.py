"""研究报告：导出（CSV/XLSX）与研究记录。"""
from __future__ import annotations

import io
import json
import sqlite3
import uuid
from datetime import datetime
from urllib.parse import quote

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.database import connect, resolve_version
from app.services import query as q

router = APIRouter(prefix="/api/reports", tags=["reports"])


def db():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def _disp(filename: str) -> str:
    """Content-Disposition 需兼容非 ASCII 文件名：ascii 回退 + UTF-8 编码。"""
    ascii_name = filename.encode("ascii", "ignore").decode() or "export"
    if "." not in ascii_name:
        ascii_name = "export" + (filename[filename.rfind("."):] if "." in filename else "")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"


def _csv(df: pd.DataFrame, filename: str) -> StreamingResponse:
    buf = io.StringIO()
    df.to_csv(buf, index=False, encoding="utf-8-sig")
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue().encode("utf-8-sig")]), media_type="text/csv",
                             headers={"Content-Disposition": _disp(filename)})


def _xlsx(sheets: dict[str, pd.DataFrame], filename: str) -> StreamingResponse:
    bio = io.BytesIO()
    with pd.ExcelWriter(bio, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name[:28], index=False)
    bio.seek(0)
    return StreamingResponse(bio, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": _disp(filename)})


@router.get("/export/funds")
def export_funds(category: str = "", manager_id: str = "", kw: str = "", sort: str = "aum_yi",
                 fmt: str = "xlsx", version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    v = resolve_version(conn, version)
    data = q.fund_list(conn, v, None, kw, category, manager_id, sort=sort, page=1, size=5000)
    df = pd.DataFrame(data["items"])
    if df.empty:
        raise HTTPException(404, "无数据可导出")
    rename = {"fund_code": "基金代码", "fund_name": "基金名称", "category_name": "一级分类",
              "sub_category": "二级分类", "manager_name": "管理人", "inception_date": "成立日",
              "aum_yi": "规模(亿元)", "shares_yi": "份额(亿份)", "net_inflow_yi": "估算净申购(亿元)",
              "mgmt_fee": "管理费(%)", "custody_fee": "托管费(%)", "sales_service_fee": "销售服务费(%)",
              "ret_1m": "近1月收益(%)", "ret_3m": "近3月收益(%)", "ret_6m": "近6月收益(%)",
              "ret_1y": "近1年收益(%)", "ret_ytd": "年初至今(%)", "ann_vol_1y": "年化波动(%)",
              "max_drawdown_1y": "最大回撤(%)", "peer_rank": "同类排名", "peer_count": "同类数量"}
    df = df[[c for c in rename if c in df.columns]].rename(columns=rename)
    meta = pd.DataFrame([dict(项目="统计截止日", 值=data["stat_date"]),
                         dict(项目="口径", 值=data["caliber"]),
                         dict(项目="导出时间", 值=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))])
    ts = datetime.now().strftime("%Y%m%d")
    if fmt == "csv":
        return _csv(df, f"fund_list_{ts}.csv")
    return _xlsx({"基金明细": df, "口径说明": meta}, f"基金明细_{ts}.xlsx")


@router.get("/export/market")
def export_market(version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    v = resolve_version(conn, version)
    sd = q.latest_stat_date(conn, v)
    ov = q.market_overview(conn, v, sd)
    st = q.market_structure(conn, v, sd, "aum_yi")
    trend = q.market_trends(conn, v, 45, "all", sd)
    contrib = q.category_contribution(conn, v, "ytd", sd)
    rank, _ = q.manager_ranking(conn, v, sd, "non_money_aum_yi", 60)
    sheets = {
        "核心指标": pd.DataFrame([dict(指标=k["label"], 数值=k["value"], 单位=k["unit"],
                                      口径=k["caliber"]) for k in ov["kpis"]]),
        "市场结构": pd.DataFrame(st["items"])[["category_name", "aum_yi", "fund_count", "share_pct", "mom_pct"]]
        .rename(columns={"category_name": "分类", "aum_yi": "规模(亿元)", "fund_count": "数量(只)",
                         "share_pct": "规模占比(%)", "mom_pct": "环比(%)"}),
        "规模趋势": pd.DataFrame(trend["total"])[["stat_date", "aum_yi", "fund_count", "non_money_aum_yi", "mom_pct"]]
        .rename(columns={"stat_date": "统计期", "aum_yi": "规模(亿元)", "fund_count": "数量(只)",
                         "non_money_aum_yi": "非货币规模(亿元)", "mom_pct": "环比(%)"}),
        "管理人排名": pd.DataFrame(rank)[["rank", "manager_name", "non_money_aum_yi", "aum_yi", "fund_count",
                                          "market_share_pct", "rank_change"]]
        .rename(columns={"rank": "排名", "manager_name": "管理人", "non_money_aum_yi": "非货币规模(亿元)",
                         "aum_yi": "总规模(亿元)", "fund_count": "产品数", "market_share_pct": "样本份额(%)",
                         "rank_change": "排名变化"}),
        "增长贡献": pd.DataFrame(contrib["items"])[["category_name", "aum_start", "aum_end", "delta_aum",
                                                    "contribution_pct", "growth_pct"]]
        .rename(columns={"category_name": "分类", "aum_start": "期初(亿元)", "aum_end": "期末(亿元)",
                         "delta_aum": "变化(亿元)", "contribution_pct": "贡献率(%)", "growth_pct": "变化率(%)"}),
    }
    ts = datetime.now().strftime("%Y%m%d")
    return _xlsx(sheets, f"市场专题_导出_{ts}.xlsx")


@router.get("/export/issues")
def export_issues(months: int = 24, category: str = "", manager_id: str = "",
                  version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    v = resolve_version(conn, version)
    data = q.issue_analysis(conn, v, months, None, category, manager_id)
    if not data.get("monthly"):
        raise HTTPException(404, "当前数据无可导出的全市场新发数据")
    trend = pd.DataFrame(data["monthly"])[["month", "issue_count", "establish_count", "raised_yi", "avg_raised_yi"]] \
        .rename(columns={"month": "月份", "issue_count": "进入募集期(只)", "establish_count": "公告成立(只)",
                         "raised_yi": "成立募集规模(亿元)", "avg_raised_yi": "平均单只募集(亿元)"})
    cat = pd.DataFrame(data["category_summary"])
    if not cat.empty:
        cat = cat[["category_code", "category_name", "count", "raised_yi", "share_pct"]] \
            .rename(columns={"category_code": "分类代码", "category_name": "分类", "count": "成立数量(只)",
                             "raised_yi": "募集规模(亿元)", "share_pct": "规模占比(%)"})
    top = pd.DataFrame(data["top_products"])
    if not top.empty:
        top = top[["fund_code", "fund_name", "category_name", "manager_name", "establish_date", "raised_amount_yi"]] \
            .rename(columns={"fund_code": "基金代码", "fund_name": "基金名称", "category_name": "分类",
                             "manager_name": "管理人", "establish_date": "成立日", "raised_amount_yi": "募集规模(亿元)"})
    mgr = pd.DataFrame(data["top_managers"])
    if not mgr.empty:
        mgr = mgr.rename(columns={"manager_name": "管理人", "count": "成立数量(只)",
                                  "raised_yi": "募集规模(亿元)", "share_pct": "规模占比(%)"})
    c = data.get("concentration") or {}
    meta = pd.DataFrame([
        dict(项目="统计截止日", 值=data["stat_date"]),
        dict(项目="图表窗口(月)", 值=data["months"]),
        dict(项目="头部5家集中度(%)", 值=c.get("top5_share_pct")),
        dict(项目="头部10家集中度(%)", 值=c.get("top10_share_pct")),
        dict(项目="HHI", 值=c.get("hhi")), dict(项目="口径", 值=data["note"]),
        dict(项目="导出时间", 值=datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    ])
    sheets = {"月度趋势": trend, "分类结构": cat, "头部产品": top, "管理人集中度": mgr, "口径说明": meta}
    ts = datetime.now().strftime("%Y%m%d")
    return _xlsx(sheets, f"发行专题_导出_{ts}.xlsx")


@router.get("/export/compare")
def export_compare(ids: str = "", version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    v = resolve_version(conn, version)
    fund_ids = [x for x in ids.split(",") if x][:5]
    data = q.compare_funds(conn, v, fund_ids)
    df = pd.DataFrame(data["items"])
    if df.empty:
        raise HTTPException(404, "无数据可导出")
    meta = pd.DataFrame([dict(项目="区间", 值=f"{data['start']} ~ {data['end']}"),
                         dict(项目="可比性", 值="可比" if data["comparable"] else "不可直接排名"),
                         dict(项目="口径", 值=data["caliber"])])
    ts = datetime.now().strftime("%Y%m%d")
    return _xlsx({"对比明细": df, "口径说明": meta}, f"同业对比_{ts}.xlsx")


@router.get("/export/nav")
def export_nav(fund_ids: str = "", version: str | None = None, conn: sqlite3.Connection = Depends(db)):
    v = resolve_version(conn, version)
    ids = [x for x in fund_ids.split(",") if x][:5]
    data = q.compare_funds(conn, v, ids)
    rows = []
    for s in data["series"]:
        for p in s["points"]:
            rows.append(dict(基金=s["fund_name"], 日期=p["nav_date"], 复权净值=p["nav_accum"],
                             基准化指数=p["index"]))
    ts = datetime.now().strftime("%Y%m%d")
    return _csv(pd.DataFrame(rows), f"净值序列_{ts}.csv")


@router.get("/notes")
def list_notes(conn: sqlite3.Connection = Depends(db)):
    items = []
    for r in conn.execute("SELECT * FROM research_note ORDER BY created_at DESC"):
        d = dict(r)
        d["filters"] = json.loads(d.pop("filters_json") or "{}")
        d["metrics"] = json.loads(d.pop("metrics_json") or "{}")
        items.append(d)
    return dict(items=items)


@router.post("/notes")
def save_note(payload: dict, conn: sqlite3.Connection = Depends(db)):
    nid = f"N{uuid.uuid4().hex[:10]}"
    with conn:
        conn.execute(
            "INSERT INTO research_note(note_id,title,scenario,filters_json,data_version,stat_period,summary,"
            "metrics_json,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (nid, payload.get("title", "未命名研究记录"), payload.get("scenario", "market"),
             json.dumps(payload.get("filters", {}), ensure_ascii=False),
             payload.get("data_version", ""), payload.get("stat_period", ""),
             payload.get("summary", ""), json.dumps(payload.get("metrics", {}), ensure_ascii=False),
             datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    return dict(ok=True, note_id=nid)


@router.delete("/notes/{note_id}")
def delete_note(note_id: str, conn: sqlite3.Connection = Depends(db)):
    with conn:
        conn.execute("DELETE FROM research_note WHERE note_id=?", (note_id,))
    return dict(ok=True)
