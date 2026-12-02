#!/usr/bin/env python
"""真实数据源可行性探针（只读，不写业务库）。

验证三条链路：
1. 中基协（AMAC）公募基金市场月报 PDF -> 市场级分类/合计/机构数
2. 天天基金 / 东方财富 -> 基金名录、最新净值、单只基金净值/规模/经理/费率
3. AKShare 封装接口 -> 基金名录、全量最新净值、新发基金、基金公司规模

输出：
    data/raw/real_probe/amac/*.pdf         原始 PDF
    data/raw/real_probe/amac/market.json   解析后的市场数据
    data/raw/real_probe/eastmoney/*.json   原始/解析后的产品样例
    data/raw/real_probe/report.json        汇总报告

用法（项目根目录）：
    .venv/bin/python backend/scripts/probe_real_sources.py
    .venv/bin/python backend/scripts/probe_real_sources.py --amac-months 6 --funds 20
"""
from __future__ import annotations

import argparse
import calendar
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

import requests

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "raw" / "real_probe"
UA = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
}
AMAC_BASE = "https://www.amac.org.cn/sjtj/tjbg/gmjj/"
AMAC_MONTHS = 5  # 列表分 5 页，可回溯到 2020 年


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. AMAC 市场月报
# ---------------------------------------------------------------------------
def amac_list(limit: int = 24) -> list[dict]:
    """抓取月报列表（含分页），返回按月份倒序的 {year, month, url, title}。"""
    found: dict[tuple[int, int], dict] = {}
    for page in range(AMAC_MONTHS):
        url = AMAC_BASE if page == 0 else urljoin(AMAC_BASE, f"index_{page}.html")
        r = requests.get(url, headers=UA, timeout=30)
        r.raise_for_status()
        r.encoding = r.apparent_encoding or "utf-8"
        html = r.text
        pat = re.compile(
            r'<a[^>]+href="([^"]+\.pdf)"[^>]*>(?:(?!</a>).)*?公募基金市场数据（(\d{4})年(\d{1,2})月）',
            re.S,
        )
        for m in pat.finditer(html):
            href, year, month = m.group(1), int(m.group(2)), int(m.group(3))
            found[(year, month)] = {
                "year": year,
                "month": month,
                "title": f"公募基金市场数据（{year}年{month}月）",
                "url": urljoin(url, href),
            }
    return sorted(found.values(), key=lambda x: (x["year"], x["month"]), reverse=True)[:limit]


AMAC_ROW = re.compile(
    r"(封闭式基金|开放式基金|其中：股票基金|其中：混合基金|其中：债券基金|其中：货币基金|"
    r"其中：QDII基金|股票基金|债券基金|货币市场基金|混合基金|基金中基金|其他基金|全部|合计)\s+"
    r"([\d,]+)\s+([\d,.]+)\s+([\d,.]+)\s+([\d,]+)\s+([\d,.]+)\s+([\d,.]+)"
)
CATEGORY_MAP = {
    "股票基金": "EQUITY",
    "其中：股票基金": "EQUITY",
    "债券基金": "BOND",
    "其中：债券基金": "BOND",
    "货币市场基金": "MMF",
    "其中：货币基金": "MMF",
    "混合基金": "HYBRID",
    "其中：混合基金": "HYBRID",
    "基金中基金": "FOF",
    "其他基金": "OTHER",
    "其中：QDII基金": "QDII",
    "封闭式基金": "CLOSED",
    "开放式基金": "OPEN",
    "全部": "ALL",
    "合计": "ALL",
}


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def amac_parse(pdf_path: Path) -> dict:
    import pdfplumber

    with pdfplumber.open(pdf_path) as pdf:
        text = "\n".join((p.extract_text() or "") for p in pdf.pages)
    text = text.replace(" ", " ")
    rows = []
    for m in AMAC_ROW.finditer(text):
        name = m.group(1)
        rows.append({
            "name": name,
            "category_code": CATEGORY_MAP[name],
            "fund_count": int(m.group(2).replace(",", "")),
            "shares_yi": _num(m.group(3)),
            "aum_yi": _num(m.group(4)),
            "prev_fund_count": int(m.group(5).replace(",", "")),
            "prev_shares_yi": _num(m.group(6)),
            "prev_aum_yi": _num(m.group(7)),
        })
    mgr = re.search(r"公募基金管理机构共\s*(\d+)\s*家", text)
    companies = re.search(r"基金管理公司\s*(\d+)\s*家", text)
    asset_mgrs = re.search(r"资产管理机构\s*(\d+)\s*家", text)
    # 旧版表述：基金管理公司 N 家 + 证券公司/资管子公司 N 家 + 保险资管 N 家
    others = re.findall(r"(?:证券公司|保险资产管理公司)[^0-9]{0,40}?(\d+)\s*家", text)
    if not mgr:
        parts = [int(companies.group(1))] if companies else []
        parts += [int(x) for x in others]
        mgr_count = sum(parts) if parts else None
    else:
        mgr_count = int(mgr.group(1))
    total_yi = re.search(r"资产净值合计\s*([\d.]+)\s*万亿元", text)
    date = re.search(r"截至\s*(\d{4})\s*年\s*(\d{1,2})\s*月底", text)
    table_date = re.search(r"[（(](\d{4})/(\d{1,2})/(\d{1,2})[）)]", text)
    stat_date = None
    if table_date:
        stat_date = (f"{int(table_date.group(1)):04d}-{int(table_date.group(2)):02d}-"
                     f"{int(table_date.group(3)):02d}")
    elif date:
        y, m = int(date.group(1)), int(date.group(2))
        stat_date = f"{y:04d}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}"
    format_ver = "six_category" if "基金中基金" in text else "closed_open"
    return {
        "stat_date": stat_date,
        "format": format_ver,
        "manager_count": mgr_count,
        "fund_company_count": int(companies.group(1)) if companies else None,
        "asset_manager_count": int(asset_mgrs.group(1)) if asset_mgrs else None,
        "total_aum_wanyi": float(total_yi.group(1)) if total_yi else None,
        "rows": rows,
        "text_head": text[:300],
    }


def probe_amac(months: int) -> dict:
    t0 = time.time()
    items = amac_list(months)
    if not items:
        print("[AMAC] 未抓到月报列表，可能页面结构变化或被限流")
        return {"items": [], "seconds": round(time.time() - t0, 1)}
    print(f"[AMAC] 列表 {len(items)} 期，最新 {items[0]['title']}")
    out = []
    for it in items:
        pdf = OUT / "amac" / f"{it['year']}-{it['month']:02d}.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)
        if not pdf.exists():
            r = requests.get(it["url"], headers=UA, timeout=60)
            r.raise_for_status()
            pdf.write_bytes(r.content)
        parsed = amac_parse(pdf)
        parsed.update({"title": it["title"], "url": it["url"], "file": str(pdf.relative_to(ROOT))})
        out.append(parsed)
        print(f"  {it['title']}: {len(parsed['rows'])} 行, 合计 {parsed['total_aum_wanyi']} 万亿, "
              f"机构 {parsed['manager_count']} 家")
    return {"items": out, "seconds": round(time.time() - t0, 1)}


# ---------------------------------------------------------------------------
# 2. 东方财富 / 天天基金
# ---------------------------------------------------------------------------
EM_HEADERS = {**UA, "Referer": "https://fund.eastmoney.com/"}


def js_value(text: str, name: str) -> str | None:
    """从 JS 源码中按括号配对截取 var name = [...] / {...}，避免正则截断。"""
    key = f"var {name}"
    i = text.find(key)
    if i < 0:
        key = f"var {name}="
        i = text.find(key)
        if i < 0:
            return None
    i = text.find("=", i) + 1
    while i < len(text) and text[i] not in "[{":
        i += 1
    start = i
    depth = 0
    quote = None
    esc = False
    while i < len(text):
        ch = text[i]
        if quote:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                quote = None
        elif ch in ('"', "'"):
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    return None


def parse_pingzhong(code: str) -> dict:
    """一只基金一个 JS：净值、累计净值、规模、当前经理、资产配置。"""
    r = requests.get(f"https://fund.eastmoney.com/pingzhongdata/{code}.js",
                     headers=EM_HEADERS, timeout=20)
    r.raise_for_status()
    text = r.content.decode("utf-8-sig", errors="ignore")

    def load(name, default):
        try:
            return json.loads(js_value(text, name))
        except Exception:
            return default

    nav = load("Data_netWorthTrend", [])
    accum = load("Data_ACWorthTrend", [])
    scale = load("Data_fluctuationScale", {"categories": [], "series": []})
    managers = load("Data_currentFundManager", [])
    name = re.search(r'var\s+fS_name\s*=\s*"([^"]*)"', text)
    return {
        "code": code,
        "name": name.group(1) if name else None,
        "nav_points": len(nav),
        "nav_first": nav[0]["x"] if nav else None,
        "nav_last": nav[-1]["x"] if nav else None,
        "latest_nav": nav[-1]["y"] if nav else None,
        "latest_accum": accum[-1][1] if accum else None,
        "scale_quarters": len(scale.get("categories", [])),
        "latest_aum_yi": scale.get("series", [{}])[-1].get("y") if scale.get("series") else None,
        "managers": [m.get("name") for m in managers],
        "raw_bytes": len(r.content),
    }


def parse_gmbd(code: str) -> dict:
    """规模变动接口：季度申购/赎回/期末份额/期末净资产（可回溯全部历史）。"""
    r = requests.get("https://fundf10.eastmoney.com/FundArchivesDatas.aspx",
                     params={"type": "gmbd", "mode": 0, "code": code},
                     headers=EM_HEADERS, timeout=20)
    r.raise_for_status()
    rows = re.findall(
        r"<tr><td>(\d{4}-\d{2}-\d{2})</td><td[^>]*>([^<]*)</td><td[^>]*>([^<]*)</td>"
        r"<td[^>]*>([^<]*)</td><td[^>]*>([^<]*)</td><td[^>]*>([^<]*)</td></tr>",
        r.text,
    )
    def f(x):
        x = x.strip()
        if x in ("", "---"):
            return None
        return float(x.replace(",", "").replace("%", ""))
    parsed = [
        {"date": d, "subscribe_yi": f(sub), "redeem_yi": f(red),
         "shares_yi": f(sh), "aum_yi": f(aum), "aum_change": f(chg)}
        for d, sub, red, sh, aum, chg in rows[:4]
    ]
    return {"code": code, "quarters": len(rows), "recent": parsed}


def parse_adjusted_return(code: str) -> dict:
    """累计收益率（已处理分红再投）——用于一致的区间业绩口径。"""
    r = requests.get("https://api.fund.eastmoney.com/pinzhong/LJSYLZS",
                     params={"fundCode": code, "indexcode": "000300", "type": "se"},
                     headers=EM_HEADERS, timeout=20)
    r.raise_for_status()
    data = (r.json().get("Data") or [{}])[0].get("data") or []
    return {"code": code, "points": len(data), "first": data[0] if data else None,
            "last": data[-1] if data else None}


def probe_eastmoney(limit: int) -> dict:
    import akshare as ak

    t0 = time.time()
    result: dict = {}
    (OUT / "eastmoney").mkdir(parents=True, exist_ok=True)

    print("[EM] 基金名录 ...")
    names = ak.fund_name_em()
    result["fund_name_rows"] = len(names)
    result["types"] = names["基金类型"].value_counts().head(12).to_dict()
    _write_json(OUT / "eastmoney" / "fund_names.json",
                names.head(500).to_dict(orient="records"))

    print("[EM] 全量最新净值 ...")
    nav = ak.fund_open_nav_em()
    result["latest_nav_rows"] = len(nav)
    _write_json(OUT / "eastmoney" / "latest_nav.json", nav.head(200).to_dict(orient="records"))

    print("[EM] 货币基金 ...")
    mmf = ak.fund_money_yield_em()
    result["mmf_rows"] = len(mmf)

    print("[EM] 基金公司规模 ...")
    aum = ak.fund_aum_em()
    result["company_aum_rows"] = len(aum)

    print("[EM] 新发基金 ...")
    new = ak.fund_new_found_em()
    result["new_fund_rows"] = len(new)

    # 深度样例：按类型分层取前 N 只，避免只测一类
    picked: list[str] = []
    for typ in ["股票型", "混合型", "债券型", "指数型", "QDII", "FOF", "货币型"]:
        sub = names[names["基金类型"].astype(str).str.startswith(typ)]["基金代码"].tolist()
        picked.extend(sub[: max(2, limit // 7)])
    picked = list(dict.fromkeys(picked))[:limit]
    if not picked:
        result["deep_sample"] = []
        result["deep_ok"] = 0
        result["seconds"] = round(time.time() - t0, 1)
        return result
    print(f"[EM] 深度抓取 {len(picked)} 只：pingzhongdata + gmbd + 累计收益率 ...")

    def one(code: str) -> dict:
        row = {"code": code}
        for key, fn in (("pingzhong", parse_pingzhong),
                        ("gmbd", parse_gmbd),
                        ("adj_return", parse_adjusted_return)):
            try:
                row[key] = fn(code)
            except Exception as e:
                row[key] = {"error": f"{type(e).__name__}: {str(e)[:120]}"}
        return row

    with ThreadPoolExecutor(max_workers=6) as ex:
        deep = list(ex.map(one, picked))
    result["deep_sample"] = deep
    result["deep_ok"] = sum(1 for d in deep if "error" not in d.get("pingzhong", {}))
    _write_json(OUT / "eastmoney" / "deep_sample.json", deep)

    print("[EM] 单只档案样例（雪球基础信息 + 费率）...")
    try:
        import akshare as ak2
        basic = ak2.fund_individual_basic_info_xq(symbol=picked[0])
        result["basic_info"] = basic.to_dict(orient="records")
        fee = ak2.fund_fee_em(symbol=picked[0], indicator="运作费用")
        result["fee"] = fee.to_dict(orient="records")
    except Exception as e:
        result["basic_info_error"] = f"{type(e).__name__}: {str(e)[:200]}"

    result["seconds"] = round(time.time() - t0, 1)
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--amac-months", type=int, default=6)
    ap.add_argument("--funds", type=int, default=14)
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    report = {"generated_at": datetime.now().isoformat(timespec="seconds")}
    print("=" * 60)
    report["amac"] = probe_amac(args.amac_months)
    print("=" * 60)
    report["eastmoney"] = probe_eastmoney(args.funds)
    _write_json(OUT / "report.json", report)
    print("=" * 60)
    print(json.dumps({k: v for k, v in report["eastmoney"].items()
                      if k not in ("deep_sample", "basic_info", "fee")},
                     ensure_ascii=False, indent=2))
    print(f"\n报告: {OUT / 'report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
