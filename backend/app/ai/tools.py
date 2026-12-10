"""AI 研究问答的白名单工具。

原则：
- 只调用 services.query 中已经存在的只读查询；
- 不接受 SQL，不接受任意表/字段；
- 每次工具结果都转成 FactBundle，供引用校验与前端下钻。
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any

from app.ai.context import ContextError, FactBook, build_context
from app.services import query as q


class ToolError(ValueError):
    """工具参数不合法。"""


@dataclass
class ToolResult:
    name: str
    ok: bool
    summary: str = ""
    facts: list[dict] = field(default_factory=list)
    entities: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    suggested: list[dict] = field(default_factory=list)
    stat_date: str | None = None
    error: str = ""


def _ok(name: str, summary: str, **kw) -> ToolResult:
    return ToolResult(name=name, ok=True, summary=summary, **kw)


def _err(name: str, error: str) -> ToolResult:
    return ToolResult(name=name, ok=False, error=error, summary=f"工具执行失败：{error}")


def _str(args: dict, key: str, default: str = "", max_len: int = 80, required: bool = False) -> str:
    v = args.get(key, default)
    if v is None:
        v = default
    if not isinstance(v, str):
        raise ToolError(f"参数 {key} 必须是字符串")
    v = v.strip()
    if required and not v:
        raise ToolError(f"缺少参数 {key}")
    if len(v) > max_len:
        raise ToolError(f"参数 {key} 过长")
    return v


def _int(args: dict, key: str, default: int, lo: int, hi: int) -> int:
    v = args.get(key, default)
    if v is None:
        v = default
    try:
        n = int(v)
    except (TypeError, ValueError) as exc:
        raise ToolError(f"参数 {key} 必须是整数") from exc
    if n < lo or n > hi:
        raise ToolError(f"参数 {key} 必须在 {lo}~{hi} 之间")
    return n


def _date(args: dict, key: str) -> str:
    v = _str(args, key, max_len=10)
    if v and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        raise ToolError(f"参数 {key} 必须是 YYYY-MM-DD")
    return v


def _period(args: dict) -> str:
    v = _str(args, "period_type", "ytd", max_len=8)
    if v not in {"mom", "qoq", "ytd", "yoy"}:
        raise ToolError("period_type 只支持 mom / qoq / ytd / yoy")
    return v


def _ids(args: dict, key: str, lo: int, hi: int) -> list[str]:
    v = args.get(key) or []
    if isinstance(v, str):
        v = [x.strip() for x in v.split(",") if x.strip()]
    if not isinstance(v, list):
        raise ToolError(f"参数 {key} 必须是字符串数组")
    out = []
    for x in v:
        if not isinstance(x, str) or not x.strip():
            raise ToolError(f"参数 {key} 包含非法 ID")
        if len(x.strip()) > 40:
            raise ToolError(f"参数 {key} 包含过长 ID")
        if x.strip() not in out:
            out.append(x.strip())
    if len(out) < lo or len(out) > hi:
        raise ToolError(f"参数 {key} 需要 {lo}~{hi} 个 ID")
    return out


def _context_result(conn: sqlite3.Connection, vid: str, name: str, params: dict,
                    summary: str) -> ToolResult:
    try:
        ctx = build_context(conn, vid, params)
    except ContextError as exc:
        return _err(name, str(exc))
    return _ok(
        name,
        summary or ctx.get("title") or name,
        facts=ctx.get("facts") or [],
        notes=[x for x in (ctx.get("notes") or []) if x],
        suggested=ctx.get("suggested") or [],
        stat_date=ctx.get("stat_date"),
    )


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------

def _search_entities(conn: sqlite3.Connection, vid: str, args: dict) -> ToolResult:
    query = _str(args, "query", required=True, max_len=60)
    like = f"%{query}%"
    funds = [dict(r) for r in conn.execute(
        "SELECT fund_id, fund_code, fund_name, category_code, sub_category, manager_id, manager_name "
        "FROM dim_fund WHERE version_id=? AND (fund_name LIKE ? OR fund_code LIKE ?) "
        "ORDER BY fund_name LIMIT 6", (vid, like, like))]
    managers = [dict(r) for r in conn.execute(
        "SELECT manager_id, manager_name, short_name FROM dim_manager "
        "WHERE version_id=? AND (manager_name LIKE ? OR short_name LIKE ?) ORDER BY manager_name LIMIT 6",
        (vid, like, like))]
    cats = [dict(r) for r in conn.execute(
        "SELECT category_code, category_name FROM dim_category "
        "WHERE version_id=? AND level=1 AND category_name LIKE ? ORDER BY category_name LIMIT 6",
        (vid, like))]

    entities: list[dict] = []
    for f in funds:
        entities.append(dict(type="fund", id=f["fund_id"], name=f["fund_name"], code=f["fund_code"],
                             category_code=f["category_code"], category_name=_cat_name(f["category_code"]),
                             sub_category=f["sub_category"], manager_id=f["manager_id"],
                             manager_name=f["manager_name"], drill=f"/funds/{f['fund_id']}"))
    for m in managers:
        entities.append(dict(type="manager", id=m["manager_id"], name=m["manager_name"],
                             short_name=m.get("short_name"), drill=f"/managers/{m['manager_id']}"))
    for c in cats:
        entities.append(dict(type="category", id=c["category_code"], name=c["category_name"],
                             drill=f"/research?tab=type&category={c['category_code']}"))

    fb = FactBook()
    fb.add("匹配产品数量", len(funds), unit="只", metric="matched_funds", scope="sample",
           caliber="按名称/代码模糊匹配，最多展示 6 个", source="dim_fund")
    fb.add("匹配管理人数量", len(managers), unit="家", metric="matched_managers", scope="sample",
           caliber="按名称/简称模糊匹配，最多展示 6 个", source="dim_manager")
    fb.add("匹配一级分类数量", len(cats), unit="个", metric="matched_categories", scope="market",
           caliber="按分类名称模糊匹配", source="dim_category")
    return _ok(
        "search_entities",
        f"匹配到 {len(funds)} 只产品、{len(managers)} 家管理人、{len(cats)} 个一级分类",
        facts=fb.facts, entities=entities,
        notes=["实体搜索结果只用于定位 ID；具体指标需继续调用详情/列表工具。"],
        suggested=[{"label": "打开产品研究", "path": f"/funds?q={query}"}],
    )


def _cat_name(code: str) -> str:
    return q.CAT_NAME.get(code, code)


def _fund_list(conn: sqlite3.Connection, vid: str, args: dict) -> ToolResult:
    sd = _date(args, "stat_date")
    text = _str(args, "query", max_len=60)
    category = _str(args, "category", max_len=20)
    manager_id = _str(args, "manager_id", max_len=40)
    sort = _str(args, "sort", "aum_yi", max_len=20)
    size = _int(args, "size", 8, 1, 10)
    data = q.fund_list(conn, vid, sd or None, q=text, category=category, manager_id=manager_id,
                       sort=sort, size=size)
    items = data.get("items") or []
    fb = FactBook()
    fb.add("匹配产品数量", data.get("total"), unit="只", metric="matched_funds", scope="sample",
           stat_date=data.get("stat_date"), caliber="产品明细样本口径", source="dim_fund")
    for i, f in enumerate(items, 1):
        name = f["fund_name"]
        fb.add(f"{name} 规模", f.get("aum_yi"), unit="亿元", metric=f["fund_id"],
               stat_date=data.get("stat_date"), scope="sample", caliber="产品明细样本口径",
               source="fact_fund_monthly", drill=f.get("detail"),
               extra={"rank_in_result": i, "category_name": f.get("category_name"),
                      "ret_1y": f.get("ret_1y"), "ret_ytd": f.get("ret_ytd"),
                      "total_fee_pct": f.get("total_fee_pct"),
                      "peer_rank": f.get("peer_rank"), "peer_count": f.get("peer_count")})
        fb.add(f"{name} 近1年收益", f.get("ret_1y"), unit="%", metric=f["fund_id"],
               stat_date=data.get("stat_date"), scope="sample", caliber="代表份额复权净值区间收益",
               source="fact_fund_perf", drill=f.get("detail"))
    entities = [dict(type="fund", id=f["fund_id"], name=f["fund_name"], code=f.get("fund_code"),
                     category_code=f.get("category_code"), category_name=f.get("category_name"),
                     manager_id=f.get("manager_id"), manager_name=f.get("manager_name"),
                     drill=f.get("detail")) for f in items]
    scope = f"，管理人 {manager_id}" if manager_id else ""
    return _ok(
        "fund_list",
        f"按条件返回 {len(items)} 只产品（匹配总数 {data.get('total') or 0}）{scope}",
        facts=fb.facts, entities=entities,
        notes=[data.get("caliber") or "列表为产品明细样本口径。"],
        suggested=[{"label": "打开产品研究", "path": "/funds"}],
        stat_date=data.get("stat_date"),
    )


def _data_quality(conn: sqlite3.Connection, vid: str, args: dict) -> ToolResult:
    issues = [dict(r) for r in conn.execute(
        "SELECT rule_code, severity, affected_rows, message, sample FROM data_quality_issue "
        "WHERE version_id=? ORDER BY severity, rule_code", (vid,))]
    errors = [x for x in issues if x.get("severity") == "error"]
    warns = [x for x in issues if x.get("severity") == "warn"]
    recon: list[dict] = []
    try:
        recon = [dict(r) for r in conn.execute(
            "SELECT * FROM reconciliation_result WHERE version_id=? LIMIT 10", (vid,))]
    except sqlite3.OperationalError:
        recon = []
    fb = FactBook()
    fb.add("数据质量问题总数", len(issues), unit="项", metric="quality_issue_count",
           scope="data", caliber="当前数据版本清洗与校验问题", source="data_quality_issue")
    fb.add("其中错误级问题", len(errors), unit="项", metric="quality_error_count",
           scope="data", caliber="severity=error", source="data_quality_issue")
    fb.add("其中警告级问题", len(warns), unit="项", metric="quality_warn_count",
           scope="data", caliber="severity=warn", source="data_quality_issue")
    for issue in issues[:12]:
        fb.add(f"{issue['rule_code']} 影响行数", issue.get("affected_rows"), unit="行",
               metric=issue["rule_code"], scope="data", caliber=issue.get("message") or "",
               source="data_quality_issue", extra={"severity": issue.get("severity")})
    notes = [f"{x['rule_code']}（{x.get('severity')}）：{x.get('message') or '—'}" for x in issues[:6]]
    if recon:
        notes.append(f"官方口径对账记录 {len(recon)} 条。")
    return _ok(
        "data_quality",
        f"当前版本共 {len(issues)} 项质量问题，其中错误 {len(errors)} 项、警告 {len(warns)} 项",
        facts=fb.facts, notes=notes,
        suggested=[{"label": "查看数据中心", "path": "/datacenter"}],
    )


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

_HANDLERS = {
    "search_entities": _search_entities,
    "market_overview": lambda c, v, a: _context_result(
        c, v, "market_overview",
        {"scene": "market", "stat_date": _date(a, "stat_date"), "period_type": _period(a)},
        "返回全市场总览、结构、增长贡献、样本管理人与区间规模变化"),
    "category_analysis": lambda c, v, a: _context_result(
        c, v, "category_analysis",
        {"scene": "category", "stat_date": _date(a, "stat_date"),
         "category": _str(a, "category", max_len=20), "period_type": _period(a)},
        "返回指定一级分类（为空时取规模最大分类）的结构、增长、估算资金流与样本产品"),
    "manager_ranking": lambda c, v, a: _context_result(
        c, v, "manager_ranking",
        {"scene": "manager", "stat_date": _date(a, "stat_date")},
        "返回样本口径管理人非货币规模排名、集中度与头部管理人"),
    "manager_detail": lambda c, v, a: _context_result(
        c, v, "manager_detail",
        {"scene": "manager", "stat_date": _date(a, "stat_date"),
         "manager_id": _str(a, "manager_id", required=True, max_len=40)},
        "返回指定管理人的规模、排名、产品结构、费率与样本产品"),
    "fund_detail": lambda c, v, a: _context_result(
        c, v, "fund_detail",
        {"scene": "fund", "stat_date": _date(a, "stat_date"),
         "fund_id": _str(a, "fund_id", required=True, max_len=40)},
        "返回指定产品的规模、费率、风险收益、同类排名与历史序列"),
    "compare_funds": lambda c, v, a: _context_result(
        c, v, "compare_funds",
        {"scene": "compare_funds", "stat_date": _date(a, "stat_date"),
         "fund_ids": _ids(a, "fund_ids", 2, 5),
         "start": _date(a, "start"), "end": _date(a, "end")},
        "返回 2~5 只产品的规模、收益、波动、回撤、费率与可比性提示"),
    "fund_list": _fund_list,
    "issue_analysis": lambda c, v, a: _context_result(
        c, v, "issue_analysis",
        {"scene": "issues", "stat_date": _date(a, "stat_date"),
         "months": _int(a, "months", 24, 6, 48),
         "category": _str(a, "category", max_len=20)},
        "返回新发基金成立数量、募集规模、同比与月度趋势"),
    "data_quality": _data_quality,
}


TOOL_DEFS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_entities",
            "description": "按名称模糊搜索产品、管理人或一级分类，返回可用于后续工具的实体 ID。用户提到具体名称但没有 ID 时先调用。",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "产品名、代码、管理人名称或分类名称"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "market_overview",
            "description": "全市场总览：最新规模、环比同比、分类结构、增长贡献、样本头部管理人与区间规模变化。",
            "parameters": {
                "type": "object",
                "properties": {
                    "stat_date": {"type": "string", "description": "统计截止日 YYYY-MM-DD，可省略"},
                    "period_type": {"type": "string", "enum": ["mom", "qoq", "ytd", "yoy"], "description": "增长贡献区间，默认 ytd"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "category_analysis",
            "description": "指定一级分类的结构、规模变化、增长贡献、估算净申购与样本产品。分类可省略。",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "description": "一级分类代码，如 EQUITY / BOND / MONEY"},
                    "stat_date": {"type": "string", "description": "统计截止日 YYYY-MM-DD，可省略"},
                    "period_type": {"type": "string", "enum": ["mom", "qoq", "ytd", "yoy"], "description": "增长贡献区间，默认 ytd"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manager_ranking",
            "description": "样本口径管理人排名：非货币规模、份额、排名变化与集中度。",
            "parameters": {
                "type": "object",
                "properties": {"stat_date": {"type": "string", "description": "统计截止日 YYYY-MM-DD，可省略"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manager_detail",
            "description": "指定管理人的规模、排名、分类结构、费率、新发与样本产品。需先通过 search_entities 获取 manager_id。",
            "parameters": {
                "type": "object",
                "properties": {
                    "manager_id": {"type": "string", "description": "管理人 ID"},
                    "stat_date": {"type": "string", "description": "统计截止日 YYYY-MM-DD，可省略"},
                },
                "required": ["manager_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fund_detail",
            "description": "指定产品的规模、费率、风险收益、同类排名、份额与历史序列。需先通过 search_entities 获取 fund_id。",
            "parameters": {
                "type": "object",
                "properties": {
                    "fund_id": {"type": "string", "description": "产品 ID"},
                    "stat_date": {"type": "string", "description": "统计截止日 YYYY-MM-DD，可省略"},
                },
                "required": ["fund_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_funds",
            "description": "2~5 只产品的同业对比：规模、区间收益、波动、回撤、费率与可比性提示。",
            "parameters": {
                "type": "object",
                "properties": {
                    "fund_ids": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 5},
                    "stat_date": {"type": "string", "description": "统计截止日 YYYY-MM-DD，可省略"},
                    "start": {"type": "string", "description": "区间开始日 YYYY-MM-DD，可省略"},
                    "end": {"type": "string", "description": "区间结束日 YYYY-MM-DD，可省略"},
                },
                "required": ["fund_ids"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fund_list",
            "description": "按名称、分类、管理人筛选产品列表，返回规模、近1年收益与费率。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "产品名称或代码关键词"},
                    "category": {"type": "string", "description": "一级分类代码"},
                    "manager_id": {"type": "string", "description": "管理人 ID"},
                    "sort": {"type": "string", "description": "排序字段，如 aum_yi / ret_1y / total_fee_pct，默认 aum_yi"},
                    "size": {"type": "integer", "description": "返回条数 1~10，默认 8"},
                    "stat_date": {"type": "string", "description": "统计截止日 YYYY-MM-DD，可省略"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "issue_analysis",
            "description": "新发基金：近 N 个月成立数量、募集规模、同比与月度趋势。",
            "parameters": {
                "type": "object",
                "properties": {
                    "months": {"type": "integer", "description": "回看月数 6~48，默认 24"},
                    "category": {"type": "string", "description": "一级分类代码，可省略"},
                    "stat_date": {"type": "string", "description": "统计截止日 YYYY-MM-DD，可省略"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "data_quality",
            "description": "当前数据版本的质量问题、错误/警告数量与受影响行数。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


def execute_tool(conn: sqlite3.Connection, vid: str, name: str, args: dict | None) -> ToolResult:
    handler = _HANDLERS.get(name)
    if not handler:
        return _err(name, f"未知工具 {name}")
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return _err(name, "工具参数必须是 JSON 对象")
    try:
        return handler(conn, vid, args)
    except ToolError as exc:
        return _err(name, str(exc))
    except Exception as exc:  # noqa: BLE001 - 工具失败交给模型说明，不中断问答
        return _err(name, f"查询失败：{exc}")


def tool_defs() -> list[dict[str, Any]]:
    return TOOL_DEFS
