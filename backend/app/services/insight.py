"""研究结论生成：只把已计算好的指标组织成文字，不虚构数字。"""
from __future__ import annotations

import sqlite3

from app.services import query as q


def _fmt(v, unit="", digits=2):
    if v is None:
        return "—"
    if isinstance(v, (int, float)):
        return f"{v:,.{digits}f}{unit}"
    return f"{v}{unit}"


def build_insight(conn: sqlite3.Connection, vid: str, scenario: str = "market",
                  stat_date: str | None = None, category: str = "", period_type: str = "ytd") -> dict:
    sd = stat_date or q.latest_stat_date(conn, vid)
    sample = bool(q.version_meta(conn, vid).get("is_sample"))
    if scenario in ("market", "overview"):
        ov = q.market_overview(conn, vid, sd)
        contrib = q.category_contribution(conn, vid, period_type, sd)
        rank, rmeta = q.manager_ranking(conn, vid, sd, "non_money_aum_yi", 10)
        bullets = []
        k = {x["key"]: x for x in ov["kpis"]}
        bullets.append(dict(
            text=f"截至 {sd}，全市场公募基金规模 {_fmt(k['total_aum']['value'], ' 亿元')}，"
                 f"较上月 {_fmt(k['total_aum']['mom_pct'], '%')}，同比 {_fmt(k['total_aum']['yoy_pct'], '%')}；"
                 f"基金数量 {_fmt(k['fund_count']['value'], ' 只', 0)}（主产品口径），份额 {_fmt(k['share_count']['value'], ' 亿份')}。",
            basis=["total_aum", "mom_pct", "yoy_pct", "fund_count"]))
        top = [x for x in contrib["items"] if (x["delta_aum"] or 0) > 0][:3]
        if top:
            s = "、".join(f"{x['category_name']} +{_fmt(x['delta_aum'], ' 亿元')}（贡献 {_fmt(x['contribution_pct'], '%')}）"
                          for x in top)
            bullets.append(dict(text=f"{period_type.upper()} 维度，规模增长主要由 {s} 驱动；"
                                     f"全市场区间规模变化 {_fmt(contrib['total_delta'], ' 亿元')}。",
                                basis=[x["category_code"] for x in top]))
        neg = [x for x in contrib["items"] if (x["delta_aum"] or 0) < 0]
        if neg:
            s = "、".join(f"{x['category_name']} {_fmt(x['delta_aum'], ' 亿元')}" for x in neg[:3])
            bullets.append(dict(text=f"同期规模收缩的类别为 {s}，需结合新发节奏与净值波动进一步判断。",
                                basis=[x["category_code"] for x in neg[:3]]))
        if rank:
            bullets.append(dict(
                text=f"样本口径下非货币规模 TOP10 管理人合计占样本市场 {_fmt(rmeta['top10_share_pct'], '%')}；"
                     f"榜首为 {rank[0]['manager_name']}（{_fmt(rank[0]['non_money_aum_yi'], ' 亿元')}，"
                     f"排名变化 {rank[0]['rank_change']:+d}）。",
                basis=[x["manager_id"] for x in rank[:10]]))
        bullets.append(dict(text=f"本期新成立基金 {ov['new_established_3m']} 只（近 3 个月），"
                                 f"处于募集期的产品 {ov['in_issue_count']} 只。",
                            basis=["new_established_3m", "in_issue_count"]))
        return dict(title="市场全景速读", scenario="market", stat_date=sd,
                    bullets=bullets, disclaimer=_disclaimer(sample), period_type=period_type,
                    caliber=ov["caliber_note"])

    if scenario in ("category", "type"):
        cat = q.market_structure(conn, vid, sd, "aum_yi")
        item = next((i for i in cat["items"] if i["category_code"] == category), None) or cat["items"][0]
        contrib = q.category_contribution(conn, vid, period_type, sd)
        c = next((x for x in contrib["items"] if x["category_code"] == item["category_code"]), None)
        trend = q.market_trends(conn, vid, 24, item["category_code"], sd)
        series = trend["categories"][0]["series"] if trend["categories"] else []
        bullets = [dict(text=f"{item['category_name']} 期末规模 {_fmt(item['aum_yi'], ' 亿元')}，"
                             f"占全市场 {_fmt(item['share_pct'], '%')}，环比 {_fmt(item['mom_pct'], '%')}；"
                             f"产品数量 {_fmt(item['fund_count'], ' 只', 0)}。", basis=["aum_yi", "share_pct"])]
        if c:
            bullets.append(dict(text=f"{period_type.upper()} 区间该类别规模变化 {_fmt(c['delta_aum'], ' 亿元')}"
                                     f"（{_fmt(c['growth_pct'], '%')}），对全市场增量的贡献率 {_fmt(c['contribution_pct'], '%')}。",
                                basis=["delta_aum", "growth_pct", "contribution_pct"]))
        if len(series) >= 13:
            a0, a1 = series[-13]["aum_yi"], series[-1]["aum_yi"]
            bullets.append(dict(text=f"近 12 个月规模由 {_fmt(a0, ' 亿元')} 变化至 {_fmt(a1, ' 亿元')}，"
                                     f"变化 {_fmt(a1 - a0, ' 亿元')}；同期数量 {series[-13]['fund_count']} → {series[-1]['fund_count']} 只。",
                                basis=["trend"]))
        flow = q.market_flow(conn, vid, sd, 12)
        fitem = next((x for x in flow["items"] if x["category_code"] == item["category_code"]), None)
        if fitem:
            bullets.append(dict(text=f"按份额变动估算，近 12 个月该类别净申购约 {_fmt(fitem['inflow_yi'], ' 亿元')}"
                                     f"（样本口径估算，非官方资金流）。", basis=["inflow_yi"]))
        return dict(title=f"{item['category_name']} 专题速读", scenario="category", stat_date=sd,
                    bullets=bullets, disclaimer=_disclaimer(sample), caliber=cat["note"])

    if scenario == "manager":
        rank, rmeta = q.manager_ranking(conn, vid, sd, "non_money_aum_yi", 20)
        top = rank[:5]
        movers = sorted(rank, key=lambda x: -abs(x["rank_change"] or 0))[:3]
        bullets = [
            dict(text=f"样本口径下非货币规模前五分位为 " +
                      "、".join(f"{x['manager_name']}（{_fmt(x['non_money_aum_yi'], ' 亿元')}）" for x in top) + "。",
                 basis=[x["manager_id"] for x in top]),
            dict(text=f"TOP10 管理人合计份额 {_fmt(rmeta['top10_share_pct'], '%')}，"
                      f"样本覆盖管理人 {rmeta['total_managers']} 家。", basis=["top10_share_pct"]),
            dict(text="排名变动最大：" + "、".join(
                f"{x['manager_name']} {'↑' if (x['rank_change'] or 0) > 0 else '↓'}{abs(x['rank_change'])} 位"
                for x in movers) + "。", basis=[x["manager_id"] for x in movers]),
        ]
        return dict(title="管理人竞争格局速读", scenario="manager", stat_date=sd,
                    bullets=bullets, disclaimer=_disclaimer(sample), caliber=rmeta["caliber"])

    if scenario == "peer":
        return dict(title="同业对比提示", scenario="peer", stat_date=sd,
                    bullets=[dict(text="对比业绩前请确认：同一区间、同一截止日、同一复权口径，且产品属于同一二级分类。", basis=[]),
                             dict(text="跨分类对比仅比较要素（费率、规模、成立时间等），系统不会对不可比产品做收益排名。", basis=[])],
                    disclaimer=_disclaimer(sample), caliber="")
    return dict(title="提示", scenario=scenario, stat_date=sd, bullets=[], disclaimer=_disclaimer(sample), caliber="")


def _disclaimer(sample: bool = True) -> str:
    if sample:
        return "以上结论全部由已落库指标复算生成；样例数据为模拟数据，结论仅用于演示分析流程，不构成投资建议。"
    return ("以上结论全部由已落库指标复算生成；市场级为 AMAC 官方统计，产品级为东方财富代表性样本，"
            "明细结论不代表全市场，不构成投资建议。")
