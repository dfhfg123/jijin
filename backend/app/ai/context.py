"""把现有查询结果整理成可引用、可审计的 FactBundle。"""
from __future__ import annotations

import sqlite3
from typing import Any

from app.services import query as q
from app.services.insight import build_insight


class ContextError(ValueError):
    """事实不足或参数不合法；路由层返回 422。"""


def _round(value: Any, digits: int = 2):
    if value is None:
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return value


def _f(value: Any, unit: str = "", digits: int = 2) -> str:
    if value is None:
        return "—"
    if isinstance(value, (int, float)):
        return f"{value:,.{digits}f}{unit}"
    return f"{value}{unit}"


def _disclaimer(sample: bool) -> str:
    if sample:
        return "AI 生成内容基于当前样例数据的已落库指标，仅用于演示分析流程，不构成投资建议。"
    return ("AI 生成内容基于当前数据版本中已落库指标；市场级为 AMAC 官方统计，产品级为东方财富代表性样本，"
            "样本结论不代表全市场，不构成投资建议。")


class FactBook:
    def __init__(self) -> None:
        self.facts: list[dict] = []

    def add(self, label: str, value: Any, *, unit: str = "", metric: str = "",
            stat_date: str | None = None, scope: str = "market", caliber: str = "",
            source: str = "", drill: str | None = None, extra: dict | None = None) -> str | None:
        if value is None:
            return None
        fid = f"F{len(self.facts) + 1}"
        fact = {
            "fact_id": fid,
            "label": label,
            "value": _round(value) if isinstance(value, float) else value,
            "unit": unit,
            "metric": metric,
            "stat_date": stat_date,
            "scope": scope,
            "caliber": caliber,
            "source": source,
            "drill": drill,
        }
        if extra:
            fact.update({k: _round(v) if isinstance(v, float) else v for k, v in extra.items() if v is not None})
        self.facts.append(fact)
        return fid


def _base(conn: sqlite3.Connection, vid: str, scene: str, title: str,
          stat_date: str | None, scope: str = "market") -> dict:
    v = q.version_meta(conn, vid)
    sample = bool(v.get("is_sample"))
    return {
        "scene": scene,
        "title": title,
        "stat_date": stat_date,
        "scope": scope,
        "version": {
            "version_id": v.get("version_id") or vid,
            "label": v.get("label"),
            "is_sample": sample,
            "created_at": v.get("created_at"),
        },
        "facts": [],
        "reference_bullets": [],
        "fallback_bullets": [],
        "notes": [],
        "caliber": "",
        "disclaimer": _disclaimer(sample),
        "suggested": [],
    }


def _finish(ctx: dict, fb: FactBook) -> dict:
    ctx["facts"] = fb.facts
    if not ctx.get("fallback_bullets"):
        ctx["fallback_bullets"] = ctx.get("reference_bullets") or []
    return ctx


# ---------------------------------------------------------------------------
# Scene builders
# ---------------------------------------------------------------------------

def _market(conn: sqlite3.Connection, vid: str, params: dict) -> dict:
    sd = params.get("stat_date") or q.latest_stat_date(conn, vid)
    ov = q.market_overview(conn, vid, sd)
    if not ov:
        raise ContextError("当前数据版本没有市场总览数据")
    sd = ov["stat_date"]
    ctx = _base(conn, vid, "market", "市场全景 AI 解读", sd, "market + sample")
    fb = FactBook()

    for k in ov.get("kpis", []):
        extra = {}
        if k.get("mom_pct") is not None:
            extra["mom_pct"] = k["mom_pct"]
        if k.get("yoy_pct") is not None:
            extra["yoy_pct"] = k["yoy_pct"]
        fb.add(k["label"], k["value"], unit=k.get("unit", ""), metric=k.get("key", ""),
               stat_date=sd, scope="market", caliber=k.get("caliber", ""),
               source="AMAC 官方月报", drill=k.get("drill"), extra=extra)

    st = q.market_structure(conn, vid, sd, "aum_yi")
    for item in (st.get("items") or [])[:6]:
        fb.add(f"{item['category_name']} 规模", item["aum_yi"], unit="亿元",
               metric=item["category_code"], stat_date=sd, scope="market",
               caliber="AMAC 行业分类口径", source="fact_market_monthly", drill=item.get("drill"),
               extra={"share_pct": item.get("share_pct"), "mom_pct": item.get("mom_pct"),
                      "fund_count": item.get("fund_count"), "is_money_market": item.get("is_money_market")})

    period_type = params.get("period_type") or "ytd"
    contrib = q.category_contribution(conn, vid, period_type, sd)
    for item in (contrib.get("items") or [])[:6]:
        fb.add(f"{item['category_name']} {period_type.upper()} 规模变化", item["delta_aum"],
               unit="亿元", metric=item["category_code"], stat_date=sd, scope="market",
               caliber="规模变化=期末-期初；贡献率=类别变化/全市场变化", source="fact_category_contribution",
               extra={"contribution_pct": item.get("contribution_pct"), "growth_pct": item.get("growth_pct")})

    rank, rmeta = q.manager_ranking(conn, vid, sd, "non_money_aum_yi", 10)
    for m in rank:
        fb.add(f"{m['manager_name']} 非货币规模", m["non_money_aum_yi"], unit="亿元",
               metric=m["manager_id"], stat_date=rmeta.get("stat_date") or sd, scope="sample",
               caliber=rmeta.get("caliber", ""), source="fact_manager_rank",
               drill=m.get("drill"), extra={"rank": m.get("rank"), "rank_change": m.get("rank_change"),
                                             "market_share_pct": m.get("market_share_pct")})
    if rmeta.get("top10_share_pct") is not None:
        fb.add("TOP10 管理人样本规模份额", rmeta["top10_share_pct"], unit="%",
               metric="top10_share_pct", stat_date=rmeta.get("stat_date") or sd, scope="sample",
               caliber=rmeta.get("caliber", ""), source="fact_manager_rank")
    if rmeta.get("total_managers") is not None:
        fb.add("样本覆盖管理人数量", rmeta["total_managers"], unit="家",
               metric="total_managers", stat_date=rmeta.get("stat_date") or sd, scope="sample",
               caliber=rmeta.get("caliber", ""), source="fact_manager_rank")

    trend = q.market_trends(conn, vid, 13, "all", sd)
    total = trend.get("total") or []
    if len(total) >= 2:
        fb.add("区间起点全市场规模", total[0]["aum_yi"], unit="亿元", metric="total_aum_start",
               stat_date=total[0]["stat_date"], scope="market", caliber="AMAC 官方统计口径",
               source="fact_market_total_monthly")
        fb.add("最新全市场规模", total[-1]["aum_yi"], unit="亿元", metric="total_aum_end",
               stat_date=total[-1]["stat_date"], scope="market", caliber="AMAC 官方统计口径",
               source="fact_market_total_monthly")
        fb.add("区间全市场规模变化", _round(total[-1]["aum_yi"] - total[0]["aum_yi"], 2),
               unit="亿元", metric="total_aum_delta", stat_date=total[-1]["stat_date"],
               scope="market", caliber="规模变化=期末-期初；不等于资金净流入",
               source="fact_market_total_monthly")

    fb.add("近3个月新成立基金数量", ov.get("new_established_3m"), unit="只",
           metric="new_established_3m", stat_date=sd, scope="sample",
           caliber="产品明细样本口径，仅覆盖跟踪样本", source="fact_issue")
    fb.add("处于募集期产品数量", ov.get("in_issue_count"), unit="只",
           metric="in_issue_count", stat_date=sd, scope="sample",
           caliber="产品明细样本口径，仅覆盖跟踪样本", source="fact_issue")
    fb.add("货币市场型基金规模", ov.get("money_market_aum_yi"), unit="亿元",
           metric="money_market_aum", stat_date=sd, scope="market",
           caliber="AMAC 官方统计口径", source="fact_market_monthly")

    ins = build_insight(conn, vid, "market", sd, period_type=period_type)
    ctx["reference_bullets"] = ins.get("bullets") or []
    ctx["fallback_bullets"] = ctx["reference_bullets"]
    ctx["notes"] = [ov.get("caliber_note", ""), st.get("note", ""), contrib.get("note", ""),
                    rmeta.get("caliber", "")]
    ctx["caliber"] = ov.get("caliber_note", "") or ins.get("caliber", "")
    ctx["suggested"] = [
        {"label": "查看分类专题", "path": "/research?tab=type"},
        {"label": "查看管理人格局", "path": "/research?tab=managers"},
        {"label": "查看新发市场", "path": "/issues"},
    ]
    return _finish(ctx, fb)


def _category(conn: sqlite3.Connection, vid: str, params: dict) -> dict:
    sd = params.get("stat_date") or q.latest_stat_date(conn, vid)
    st = q.market_structure(conn, vid, sd, "aum_yi")
    items = st.get("items") or []
    if not items:
        raise ContextError("当前数据版本没有分类结构数据")
    code = params.get("category") or ""
    item = next((x for x in items if x["category_code"] == code), None) or items[0]
    code = item["category_code"]
    period_type = params.get("period_type") or "ytd"
    ctx = _base(conn, vid, "category", f"{item['category_name']} AI 解读", sd, "market + sample")
    fb = FactBook()

    fb.add(f"{item['category_name']} 规模", item["aum_yi"], unit="亿元", metric=code,
           stat_date=sd, scope="market", caliber="AMAC 行业分类口径", source="fact_market_monthly",
           drill=item.get("drill"), extra={"share_pct": item.get("share_pct"), "mom_pct": item.get("mom_pct"),
                                            "fund_count": item.get("fund_count")})

    contrib = q.category_contribution(conn, vid, period_type, sd)
    c = next((x for x in contrib.get("items", []) if x["category_code"] == code), None)
    if c:
        fb.add(f"{item['category_name']} {period_type.upper()} 规模变化", c["delta_aum"], unit="亿元",
               metric="delta_aum", stat_date=sd, scope="market",
               caliber="规模变化=期末-期初；贡献率=类别变化/全市场变化", source="fact_category_contribution",
               extra={"contribution_pct": c.get("contribution_pct"), "growth_pct": c.get("growth_pct"),
                      "category_share_pct": item.get("share_pct")})

    trend = q.market_trends(conn, vid, 24, code, sd)
    series = (trend.get("categories") or [{}])[0].get("series") or []
    if series:
        fb.add(f"{item['category_name']} 最新规模", series[-1]["aum_yi"], unit="亿元",
               metric="category_aum_end", stat_date=series[-1]["stat_date"], scope="market",
               caliber="AMAC 行业分类口径", source="fact_market_monthly")
        if len(series) >= 13:
            a0, a1 = series[-13]["aum_yi"], series[-1]["aum_yi"]
            fb.add(f"{item['category_name']} 近12个月规模变化", _round(a1 - a0, 2), unit="亿元",
                   metric="category_aum_delta_12m", stat_date=series[-1]["stat_date"], scope="market",
                   caliber="规模变化=期末-期初；不等于资金净流入", source="fact_market_monthly")
            fb.add(f"{item['category_name']} 12个月前规模", a0, unit="亿元",
                   metric="category_aum_start", stat_date=series[-13]["stat_date"], scope="market",
                   caliber="AMAC 行业分类口径", source="fact_market_monthly")
            fb.add(f"{item['category_name']} 最新产品数量", series[-1]["fund_count"], unit="只",
                   metric="category_fund_count", stat_date=series[-1]["stat_date"], scope="market",
                   caliber="AMAC 行业分类口径", source="fact_market_monthly")

    flow = q.market_flow(conn, vid, sd, 12)
    fitem = next((x for x in flow.get("items", []) if x["category_code"] == code), None)
    if fitem:
        fb.add(f"{item['category_name']} 近12个月估算净申购", fitem["inflow_yi"], unit="亿元",
               metric="inflow_yi", stat_date=flow.get("period", {}).get("end", sd), scope="sample",
               caliber="按份额变动×期初复权净值估算，非官方资金流", source="fact_fund_monthly")

    sub_mix: dict[str, int] = {}
    for r in conn.execute("SELECT sub_category FROM dim_fund WHERE version_id=? AND category_code=?",
                          (vid, code)):
        sub_mix[r["sub_category"]] = sub_mix.get(r["sub_category"], 0) + 1
    for name, count in sorted(sub_mix.items(), key=lambda x: -x[1])[:5]:
        fb.add(f"{name} 样本产品数量", count, unit="只", metric="sub_category_fund_count",
               stat_date=sd, scope="sample", caliber="产品明细样本口径", source="dim_fund")

    top = q.fund_list(conn, vid, sd, category=code, sort="aum_yi", size=5)
    for i, f in enumerate((top.get("items") or [])[:3], 1):
        fb.add(f"{f['fund_name']} 规模", f["aum_yi"], unit="亿元", metric=f["fund_id"],
               stat_date=top.get("stat_date") or sd, scope="sample", caliber="产品明细样本口径",
               source="fact_fund_monthly", drill=f.get("detail"),
               extra={"rank_in_category_sample": i, "ret_1y": f.get("ret_1y"),
                      "peer_rank": f.get("peer_rank"), "peer_count": f.get("peer_count")})

    ins = build_insight(conn, vid, "category", sd, code, period_type)
    ctx["reference_bullets"] = ins.get("bullets") or []
    ctx["fallback_bullets"] = ctx["reference_bullets"]
    ctx["notes"] = [st.get("note", ""), contrib.get("note", ""), flow.get("caliber", "")]
    ctx["caliber"] = st.get("note", "") or ins.get("caliber", "")
    ctx["suggested"] = [
        {"label": f"查看 {item['category_name']} 产品池", "path": f"/funds?category={code}"},
        {"label": "查看增长贡献", "path": "/research?tab=growth"},
    ]
    return _finish(ctx, fb)


def _manager(conn: sqlite3.Connection, vid: str, params: dict) -> dict:
    sd = params.get("stat_date") or q.latest_stat_date(conn, vid)
    mid = params.get("manager_id") or ""
    if mid:
        d = q.manager_detail(conn, vid, mid, sd)
        if not d:
            raise ContextError("未找到该管理人")
        name = d["manager"]["manager_name"]
        sd2 = d["stat_date"]
        ctx = _base(conn, vid, "manager", f"{name} 管理人 AI 解读", sd2, "sample")
        fb = FactBook()
        r = d.get("rank") or {}
        fb.add(f"{name} 非货币规模", r.get("non_money_aum_yi"), unit="亿元", metric="non_money_aum_yi",
               stat_date=sd2, scope="sample", caliber=d.get("note", ""), source="fact_manager_rank",
               extra={"rank": r.get("rank"), "prev_rank": r.get("prev_rank"),
                      "rank_change": r.get("rank_change"), "market_share_pct": r.get("market_share_pct")})
        fb.add(f"{name} 总规模", r.get("aum_yi"), unit="亿元", metric="aum_yi", stat_date=sd2,
               scope="sample", caliber=d.get("note", ""), source="fact_manager_rank")
        fb.add(f"{name} 样本产品数量", r.get("fund_count"), unit="只", metric="fund_count",
               stat_date=sd2, scope="sample", caliber=d.get("note", ""), source="fact_manager_rank")
        fb.add(f"{name} 近12个月新发产品", d.get("new_funds_12m"), unit="只", metric="new_funds_12m",
               stat_date=sd2, scope="sample", caliber="公告成立口径，产品明细样本", source="fact_issue")
        fb.add(f"{name} 平均综合费率", d.get("avg_total_fee_pct"), unit="%", metric="avg_total_fee_pct",
               stat_date=sd2, scope="sample", caliber="管理费+托管费+销售服务费均值", source="dim_share_class")
        fb.add(f"{name} 平均近1年收益", d.get("avg_ret_1y"), unit="%", metric="avg_ret_1y",
               stat_date=sd2, scope="sample", caliber="样本产品近1年区间收益等权平均",
               source="fact_fund_perf")

        for c in (d.get("category_mix") or [])[:6]:
            fb.add(f"{name} · {c['category_name']} 规模", c["aum_yi"], unit="亿元",
                   metric=c["category_code"], stat_date=sd2, scope="sample",
                   caliber=d.get("note", ""), source="fact_manager_category_mix",
                   extra={"fund_count": c.get("fund_count")})

        for i, f in enumerate((d.get("funds") or [])[:5], 1):
            fb.add(f"{name} · {f['fund_name']} 规模", f.get("aum_yi"), unit="亿元",
                   metric=f["fund_id"], stat_date=sd2, scope="sample", caliber=d.get("note", ""),
                   source="fact_fund_monthly", drill=f.get("detail"),
                   extra={"rank_in_manager_sample": i, "ret_1y": f.get("ret_1y"),
                          "total_fee_pct": f.get("total_fee_pct")})

        hist = d.get("history") or []
        if len(hist) >= 2:
            fb.add(f"{name} 区间起点非货币规模", hist[0]["non_money_aum_yi"], unit="亿元",
                   metric="non_money_aum_start", stat_date=hist[0]["stat_date"], scope="sample",
                   caliber=d.get("note", ""), source="fact_manager_rank")
            fb.add(f"{name} 最新非货币规模", hist[-1]["non_money_aum_yi"], unit="亿元",
                   metric="non_money_aum_end", stat_date=hist[-1]["stat_date"], scope="sample",
                   caliber=d.get("note", ""), source="fact_manager_rank")
            fb.add(f"{name} 区间规模变化", _round(hist[-1]["non_money_aum_yi"] - hist[0]["non_money_aum_yi"], 2),
                   unit="亿元", metric="non_money_aum_delta", stat_date=hist[-1]["stat_date"],
                   scope="sample", caliber=d.get("note", ""), source="fact_manager_rank")

        bullets = []
        if r:
            bullets.append({"text": f"{name} 非货币规模 {_f(r.get('non_money_aum_yi'), ' 亿元')}，"
                                    f"样本排名第 {r.get('rank', '—')} 名，排名变化 {(r.get('rank_change') or 0):+d} 位。",
                            "basis": ["non_money_aum_yi", "rank"]})
        bullets.append({"text": f"样本产品 {d.get('fund_count', '—')} 只，近12个月新发 {d.get('new_funds_12m', '—')} 只；"
                                f"平均综合费率 {_f(d.get('avg_total_fee_pct'), '%', 3)}，"
                                f"平均近1年收益 {_f(d.get('avg_ret_1y'), '%')}。",
                        "basis": ["fund_count", "new_funds_12m", "avg_total_fee_pct", "avg_ret_1y"]})
        ctx["fallback_bullets"] = bullets
        ctx["notes"] = [d.get("note", "")]
        ctx["caliber"] = d.get("note", "")
        ctx["suggested"] = [
            {"label": f"查看 {name} 产品池", "path": f"/funds?manager={mid}"},
            {"label": "管理人对比", "path": f"/peers?tab=managers&mids={mid}"},
        ]
        return _finish(ctx, fb)

    rank, rmeta = q.manager_ranking(conn, vid, sd, "non_money_aum_yi", 20)
    if not rank:
        raise ContextError("当前数据版本没有管理人排名数据")
    sd = rmeta.get("stat_date") or sd
    ctx = _base(conn, vid, "manager", "管理人竞争格局 AI 解读", sd, "sample")
    fb = FactBook()
    for m in rank[:10]:
        fb.add(f"{m['manager_name']} 非货币规模", m["non_money_aum_yi"], unit="亿元",
               metric=m["manager_id"], stat_date=sd, scope="sample", caliber=rmeta.get("caliber", ""),
               source="fact_manager_rank", drill=m.get("drill"),
               extra={"rank": m.get("rank"), "rank_change": m.get("rank_change"),
                      "market_share_pct": m.get("market_share_pct")})
    fb.add("TOP10 管理人样本规模份额", rmeta.get("top10_share_pct"), unit="%",
           metric="top10_share_pct", stat_date=sd, scope="sample", caliber=rmeta.get("caliber", ""),
           source="fact_manager_rank")
    fb.add("样本覆盖管理人数量", rmeta.get("total_managers"), unit="家",
           metric="total_managers", stat_date=sd, scope="sample", caliber=rmeta.get("caliber", ""),
           source="fact_manager_rank")
    movers = sorted(rank, key=lambda x: -abs(x.get("rank_change") or 0))[:3]
    for m in movers:
        fb.add(f"{m['manager_name']} 排名变化", m.get("rank_change"), unit="位",
               metric="rank_change", stat_date=sd, scope="sample", caliber=rmeta.get("caliber", ""),
               source="fact_manager_rank", drill=m.get("drill"))

    ins = build_insight(conn, vid, "manager", sd)
    ctx["reference_bullets"] = ins.get("bullets") or []
    ctx["fallback_bullets"] = ctx["reference_bullets"]
    ctx["notes"] = [rmeta.get("caliber", "")]
    ctx["caliber"] = rmeta.get("caliber", "")
    ctx["suggested"] = [{"label": "查看管理人专题", "path": "/research?tab=managers"}]
    return _finish(ctx, fb)


def _fee_total(primary: dict) -> float | None:
    fees = [primary.get("mgmt_fee"), primary.get("custody_fee"), primary.get("sales_service_fee")]
    fees = [x for x in fees if x is not None]
    return round(sum(fees), 4) if fees else None


def _fund(conn: sqlite3.Connection, vid: str, params: dict) -> dict:
    fid = params.get("fund_id") or ""
    if not fid:
        raise ContextError("产品解读需要 fund_id")
    d = q.fund_detail(conn, vid, fid, params.get("stat_date"))
    if not d:
        raise ContextError("未找到该产品")
    f = d["fund"]
    perf = d.get("perf") or {}
    primary = d.get("primary_share") or {}
    sd = d["stat_date"]
    ctx = _base(conn, vid, "fund", f"{f['fund_name']} 产品 AI 解读", sd, "sample")
    fb = FactBook()
    scope_caliber = "产品明细样本口径；规模为各份额加总"

    hist = d.get("scale_history") or []
    if hist:
        fb.add(f"{f['fund_name']} 产品规模", hist[-1]["aum_yi"], unit="亿元", metric="aum_yi",
               stat_date=hist[-1]["stat_date"], scope="sample", caliber=scope_caliber,
               source="fact_fund_monthly")
        if len(hist) >= 2:
            fb.add(f"{f['fund_name']} 区间规模变化", _round(hist[-1]["aum_yi"] - hist[0]["aum_yi"], 2),
                   unit="亿元", metric="aum_delta", stat_date=hist[-1]["stat_date"], scope="sample",
                   caliber="规模变化=期末-期初；不等于资金净流入", source="fact_fund_monthly")
            fb.add(f"{f['fund_name']} 区间起点规模", hist[0]["aum_yi"], unit="亿元",
                   metric="aum_start", stat_date=hist[0]["stat_date"], scope="sample",
                   caliber=scope_caliber, source="fact_fund_monthly")

    for key, label in [("ret_1m", "近1月收益"), ("ret_3m", "近3月收益"), ("ret_6m", "近6月收益"),
                       ("ret_1y", "近1年收益"), ("ret_ytd", "年初至今收益"),
                       ("ret_since_inception", "成立以来收益"), ("ann_vol_1y", "近1年年化波动"),
                       ("max_drawdown_1y", "近1年最大回撤")]:
        fb.add(f"{f['fund_name']} {label}", perf.get(key), unit="%", metric=key, stat_date=sd,
               scope="sample", caliber="复权累计净值区间收益；波动/回撤为近1年周频",
               source="fact_fund_perf")
    for key, label in [("peer_rank", "同类排名"), ("peer_count", "同类产品数量"),
                       ("peer_percentile", "同类分位")]:
        unit = "%" if key == "peer_percentile" else ("只" if key == "peer_count" else "名")
        fb.add(f"{f['fund_name']} {label}", perf.get(key), unit=unit, metric=key, stat_date=sd,
               scope="sample", caliber="同类=同一二级分类", source="fact_fund_perf")

    for key, label in [("mgmt_fee", "管理费率"), ("custody_fee", "托管费率"),
                       ("sales_service_fee", "销售服务费率"), ("subscription_fee", "申购费率"),
                       ("redemption_fee", "赎回费率")]:
        fb.add(f"{f['fund_name']} {label}", primary.get(key), unit="%", metric=key, stat_date=sd,
               scope="sample", caliber="年化费率；申购赎回为单次费率", source="dim_share_class")

    issue = d.get("issue") or {}
    fb.add(f"{f['fund_name']} 成立募集规模", issue.get("raised_amount_yi"), unit="亿元",
           metric="raised_amount_yi", stat_date=issue.get("establish_date") or sd, scope="sample",
           caliber="产品明细样本新发口径", source="fact_issue")

    for p in (d.get("peers") or [])[:3]:
        fb.add(f"同类产品 {p['fund_name']} 近1年收益", p.get("ret_1y"), unit="%",
               metric=p["fund_id"], stat_date=sd, scope="sample",
               caliber=f"同类排名 {p.get('peer_rank')}/{p.get('peer_count')}", source="fact_fund_perf",
               extra={"aum_yi": p.get("aum_yi"), "peer_rank": p.get("peer_rank"),
                      "peer_count": p.get("peer_count")})

    bullets = [
        {"text": f"{f['fund_name']} 属于 {f['category_name']} · {f['sub_category']}，"
                 f"统计截止 {sd}，代表份额 {primary.get('share_name', '—')}。",
         "basis": ["fund"]},
        {"text": f"近1年收益 {_f(perf.get('ret_1y'), '%')}，同类排名 {perf.get('peer_rank', '—')}/"
                 f"{perf.get('peer_count', '—')}，同类分位 {_f(perf.get('peer_percentile'), '%')}；"
                 f"年化波动 {_f(perf.get('ann_vol_1y'), '%')}，最大回撤 {_f(perf.get('max_drawdown_1y'), '%')}。",
         "basis": ["ret_1y", "peer_rank", "ann_vol_1y", "max_drawdown_1y"]},
        {"text": f"产品规模 {_f(hist[-1]['aum_yi'] if hist else None, ' 亿元')}；"
                 f"综合费率 {_f(_fee_total(primary), '%', 3)}。",
         "basis": ["aum_yi", "mgmt_fee", "custody_fee", "sales_service_fee"]},
    ]
    ctx["fallback_bullets"] = bullets
    ctx["notes"] = list((d.get("caliber") or {}).values())
    ctx["caliber"] = "；".join((d.get("caliber") or {}).values())
    ctx["suggested"] = [
        {"label": "加入同业对比", "path": f"/peers?tab=funds&ids={fid}"},
        {"label": f"查看 {f['manager_name']} 管理人", "path": f"/managers/{f['manager_id']}"},
    ]
    return _finish(ctx, fb)


def _compare_funds(conn: sqlite3.Connection, vid: str, params: dict) -> dict:
    raw_ids = params.get("fund_ids") or []
    if isinstance(raw_ids, str):
        raw_ids = [x for x in raw_ids.split(",") if x]
    ids = [x for x in raw_ids if x][:5]
    if not ids:
        raise ContextError("同业对比解读需要至少一只产品")
    d = q.compare_funds(conn, vid, ids, params.get("start", ""), params.get("end", ""),
                        params.get("stat_date"))
    items = d.get("items") or []
    if not items:
        raise ContextError("所选产品没有可对比数据")
    ctx = _base(conn, vid, "compare_funds", "同业对比 AI 解读", d.get("end") or d.get("stat_date"), "sample")
    fb = FactBook()
    for item in items:
        name = item["fund_name"]
        for key, label, unit in [("aum_yi", "规模", "亿元"), ("range_ret", "区间收益", "%"),
                                 ("ret_1y", "近1年收益", "%"), ("ret_ytd", "年初至今收益", "%"),
                                 ("ann_vol_1y", "年化波动", "%"), ("max_drawdown_1y", "最大回撤", "%"),
                                 ("peer_percentile", "同类分位", "%"), ("total_fee_pct", "综合费率", "%"),
                                 ("peer_rank", "同类排名", "名"), ("peer_count", "同类数量", "只")]:
            fb.add(f"{name} {label}", item.get(key), unit=unit, metric=f"{item['fund_id']}_{key}",
                   stat_date=d.get("end"), scope="sample", caliber=d.get("caliber", ""),
                   source="fact_fund_perf" if key not in ("aum_yi", "total_fee_pct") else
                   ("fact_fund_monthly" if key == "aum_yi" else "dim_share_class"),
                   extra={"fund_id": item["fund_id"], "manager_name": item.get("manager_name"),
                          "category_name": item.get("category_name")})
    n = len(items)
    comparable = bool(d.get("comparable"))
    warnings = d.get("warnings") or []
    bullets = [
        {"text": f"本次对比覆盖 {n} 只产品，区间 {d.get('start') or '—'} 至 {d.get('end') or '—'}；"
                 f"{'所选产品属于同一二级分类，可直接比较。' if comparable else '所选产品存在分类差异，不应直接做收益排名。'}",
         "basis": ["compare"]},
        {"text": "收益统一使用复权累计净值、同一区间与同一截止日；跨分类仅比较费率、规模、成立时间等要素。",
         "basis": ["caliber"]},
    ]
    if warnings:
        bullets.append({"text": "可比性提示：" + "；".join(w.get("message", str(w)) if isinstance(w, dict) else str(w) for w in warnings),
                        "basis": ["comparable"]})
    ctx["fallback_bullets"] = bullets
    ctx["notes"] = [d.get("caliber", "")] + [
        (w.get("message") if isinstance(w, dict) else str(w)) for w in warnings
    ]
    ctx["caliber"] = d.get("caliber", "")
    ctx["suggested"] = [{"label": "返回同业对比", "path": "/peers?tab=funds"}]
    return _finish(ctx, fb)


def _issues(conn: sqlite3.Connection, vid: str, params: dict) -> dict:
    sd = params.get("stat_date") or q.latest_stat_date(conn, vid)
    months = int(params.get("months") or 24)
    d = q.issue_analysis(conn, vid, months, sd, params.get("category", ""), params.get("manager_id", ""))
    if not d.get("monthly") and not d.get("summary"):
        raise ContextError("当前数据暂无全市场新发数据")
    sd = d.get("stat_date") or sd
    ctx = _base(conn, vid, "issues", "新发市场 AI 解读", sd, "market")
    fb = FactBook()
    s = d.get("summary") or {}
    for key, label, unit in [("establish_count", "近12个月公告成立基金", "只"),
                             ("raised_yi", "近12个月成立募集规模", "亿元"),
                             ("avg_raised_yi", "平均单只募集规模", "亿元"),
                             ("prev_establish_count", "前12个月公告成立基金", "只"),
                             ("prev_raised_yi", "前12个月成立募集规模", "亿元"),
                             ("establish_count_yoy_pct", "成立数量同比", "%"),
                             ("raised_yi_yoy_pct", "募集规模同比", "%"),
                             ("peak_count", "近12个月单月成立峰值", "只")]:
        fb.add(label, s.get(key), unit=unit, metric=key, stat_date=sd, scope="market",
               caliber=d.get("note", ""), source="fact_issue_market",
               extra={"peak_month": s.get("peak_month")} if key == "peak_count" else None)

    c = d.get("concentration") or {}
    for key, label, unit in [("manager_count", "参与成立的管理人数量", "家"),
                             ("top5_share_pct", "TOP5 管理人募集份额", "%"),
                             ("top10_share_pct", "TOP10 管理人募集份额", "%"),
                             ("hhi", "管理人集中度 HHI", "")]:
        fb.add(label, c.get(key), unit=unit, metric=key, stat_date=sd, scope="market",
               caliber=d.get("note", ""), source="fact_issue_market")

    for x in (d.get("category_summary") or [])[:5]:
        fb.add(f"{x['category_name']} 成立募集规模", x.get("raised_yi"), unit="亿元",
               metric=x.get("category_code"), stat_date=sd, scope="market", caliber=d.get("note", ""),
               source="fact_issue_market", extra={"count": x.get("count"), "share_pct": x.get("share_pct")})
    for x in (d.get("top_managers") or [])[:5]:
        fb.add(f"{x['manager_name']} 成立募集规模", x.get("raised_yi"), unit="亿元",
               metric="manager_raised_yi", stat_date=sd, scope="market", caliber=d.get("note", ""),
               source="fact_issue_market", extra={"count": x.get("count"), "share_pct": x.get("share_pct")})
    for x in (d.get("top_products") or [])[:5]:
        fb.add(f"{x['fund_name']} 成立募集规模", x.get("raised_amount_yi"), unit="亿元",
               metric=x.get("fund_code"), stat_date=x.get("establish_date") or sd, scope="market",
               caliber=d.get("note", ""), source="fact_issue_market",
               extra={"manager_name": x.get("manager_name"), "category_name": x.get("category_name")})
    for m in (d.get("monthly") or [])[-3:]:
        fb.add(f"{m['month']} 公告成立基金数量", m.get("establish_count"), unit="只",
               metric="monthly_establish_count", stat_date=m.get("month"), scope="market",
               caliber=d.get("note", ""), source="fact_issue_market",
               extra={"issue_count": m.get("issue_count"), "raised_yi": m.get("raised_yi")})
        fb.add(f"{m['month']} 成立募集规模", m.get("raised_yi"), unit="亿元",
               metric="monthly_raised_yi", stat_date=m.get("month"), scope="market",
               caliber=d.get("note", ""), source="fact_issue_market")

    bullets = [
        {"text": f"近12个月公告成立 {s.get('establish_count', '—')} 只，募集规模 {_f(s.get('raised_yi'), ' 亿元')}，"
                 f"同比分别为 {_f(s.get('establish_count_yoy_pct'), '%')} 与 {_f(s.get('raised_yi_yoy_pct'), '%')}。",
         "basis": ["establish_count", "raised_yi", "establish_count_yoy_pct", "raised_yi_yoy_pct"]},
        {"text": f"TOP5 管理人募集份额 {_f(c.get('top5_share_pct'), '%')}，TOP10 {_f(c.get('top10_share_pct'), '%')}，"
                 f"HHI {_f(c.get('hhi'), '', 1)}。",
         "basis": ["top5_share_pct", "top10_share_pct", "hhi"]},
    ]
    ctx["fallback_bullets"] = bullets
    ctx["notes"] = [d.get("note", "")]
    ctx["caliber"] = d.get("note", "")
    ctx["suggested"] = [{"label": "查看新发专题", "path": "/issues"}]
    return _finish(ctx, fb)


def _peer(conn: sqlite3.Connection, vid: str, params: dict) -> dict:
    ids = params.get("fund_ids") or []
    if isinstance(ids, str):
        ids = [x for x in ids.split(",") if x]
    if not ids:
        raise ContextError("同业对比解读需要至少一只产品")
    return _compare_funds(conn, vid, {**params, "fund_ids": ids})


def build_context(conn: sqlite3.Connection, vid: str, params: dict) -> dict:
    scene = (params.get("scene") or "market").strip()
    scene = {"overview": "market", "type": "category", "peer": "peer"}.get(scene, scene)
    builders = {
        "market": _market,
        "category": _category,
        "manager": _manager,
        "fund": _fund,
        "compare_funds": _compare_funds,
        "issues": _issues,
        "peer": _peer,
    }
    builder = builders.get(scene)
    if not builder:
        raise ContextError(f"暂不支持该 AI 解读场景：{scene}")
    ctx = builder(conn, vid, params)
    ctx["requested_scene"] = params.get("scene") or scene
    return ctx
