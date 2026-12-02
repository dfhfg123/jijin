"""中基协（AMAC）公募基金市场月报采集。

官方月报 PDF 是市场级规模的权威来源。2025-11 起月报改为六分类
（股票/债券/货币/混合/FOF/其他），此前为封闭式/开放式 + 其中项。
本模块同时保留两种结构，六分类只从切换后开始，避免把旧结构误当新结构。
"""
from __future__ import annotations

import calendar
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

from app.config import LIVE_DIR
from app.pipeline.live.http import UA, Fetcher

AMAC_BASE = "https://www.amac.org.cn/sjtj/tjbg/gmjj/"
LIST_PAGES = 5
PARSER_VERSION = "amac-pdf-2"
OUT_DIR = LIVE_DIR / "amac"

AMAC_ROW = re.compile(
    r"(封闭式基金|开放式基金|其中：股票基金|其中：混合基金|其中：债券基金|其中：货币基金|"
    r"其中：QDII基金|股票基金|债券基金|货币市场基金|混合基金|基金中基金|其他基金|全部|合计)\s+"
    r"([\d,]+)\s+([\d,.]+)\s+([\d,.]+)\s+([\d,]+)\s+([\d,.]+)\s+([\d,.]+)"
)
CATEGORY_MAP = {
    "股票基金": "EQUITY", "其中：股票基金": "EQUITY",
    "债券基金": "BOND", "其中：债券基金": "BOND",
    "货币市场基金": "MMF", "其中：货币基金": "MMF",
    "混合基金": "HYBRID", "其中：混合基金": "HYBRID",
    "基金中基金": "FOF",
    "其他基金": "OTHER",
    "其中：QDII基金": "QDII",
    "封闭式基金": "CLOSED",
    "开放式基金": "OPEN",
    "全部": "ALL", "合计": "ALL",
}
SIX = {"EQUITY", "BOND", "MMF", "HYBRID", "FOF", "OTHER"}


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def list_reports(limit: int = 90, fetcher: Fetcher | None = None) -> list[dict]:
    fetcher = fetcher or Fetcher(min_interval=1.0)
    found: dict[tuple[int, int], dict] = {}
    for page in range(LIST_PAGES):
        url = AMAC_BASE if page == 0 else urljoin(AMAC_BASE, f"index_{page}.html")
        r = fetcher.get(url, headers=UA, timeout=40)
        r.encoding = r.apparent_encoding or "utf-8"
        pat = re.compile(
            r'<a[^>]+href="([^"]+\.pdf)"[^>]*>(?:(?!</a>).)*?公募基金市场数据（(\d{4})年(\d{1,2})月）',
            re.S,
        )
        for m in pat.finditer(r.text):
            href, year, month = m.group(1), int(m.group(2)), int(m.group(3))
            found[(year, month)] = dict(year=year, month=month,
                                        title=f"公募基金市场数据（{year}年{month}月）",
                                        url=urljoin(url, href))
    return sorted(found.values(), key=lambda x: (x["year"], x["month"]), reverse=True)[:limit]


def parse_pdf(pdf_path: Path) -> dict:
    import pdfplumber

    with pdfplumber.open(pdf_path) as pdf:
        text = "\n".join((p.extract_text() or "") for p in pdf.pages)
    rows = []
    for m in AMAC_ROW.finditer(text):
        name = m.group(1)
        rows.append(dict(name=name, category_code=CATEGORY_MAP[name],
                         fund_count=int(m.group(2).replace(",", "")),
                         shares_yi=_num(m.group(3)), aum_yi=_num(m.group(4))))
    mgr = re.search(r"公募基金管理机构共\s*(\d+)\s*家", text)
    companies = re.search(r"基金管理公司\s*(\d+)\s*家", text)
    others = re.findall(r"(?:证券公司|保险资产管理公司)[^0-9]{0,40}?(\d+)\s*家", text)
    if mgr:
        manager_count = int(mgr.group(1))
    else:
        parts = [int(companies.group(1))] if companies else []
        parts += [int(x) for x in others]
        manager_count = sum(parts) if parts else None
    total_yi = re.search(r"资产净值合计\s*([\d.]+)\s*万亿元", text)
    table_date = re.search(r"[（(](\d{4})/(\d{1,2})/(\d{1,2})[）)]", text)
    month_date = re.search(r"截至\s*(\d{4})\s*年\s*(\d{1,2})\s*月底", text)
    if table_date:
        stat_date = f"{int(table_date.group(1)):04d}-{int(table_date.group(2)):02d}-{int(table_date.group(3)):02d}"
    elif month_date:
        y, m = int(month_date.group(1)), int(month_date.group(2))
        stat_date = f"{y:04d}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}"
    else:
        stat_date = None
    return dict(stat_date=stat_date,
                format="six_category" if "基金中基金" in text else "closed_open",
                manager_count=manager_count,
                total_aum_wanyi=float(total_yi.group(1)) if total_yi else None,
                rows=rows)


def fetch_reports(months: int = 90, force: bool = False, fetcher: Fetcher | None = None,
                  progress=None) -> dict:
    """下载并解析月报，返回 market frames + 快照清单。"""
    fetcher = fetcher or Fetcher(min_interval=0.8)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    items = list_reports(months, fetcher)
    out, snapshots = [], []
    for idx, it in enumerate(items):
        pdf = OUT_DIR / f"{it['year']}-{it['month']:02d}.pdf"
        parsed_path = OUT_DIR / f"{it['year']}-{it['month']:02d}.json"
        if not pdf.exists() or force:
            r = fetcher.get(it["url"], headers=UA, timeout=60)
            pdf.parent.mkdir(parents=True, exist_ok=True)
            pdf.write_bytes(r.content)
        if parsed_path.exists() and not force:
            parsed = json.loads(parsed_path.read_text(encoding="utf-8"))
        else:
            parsed = parse_pdf(pdf)
            _json(parsed_path, parsed)
        parsed.update(title=it["title"], url=it["url"], file=str(pdf.relative_to(LIVE_DIR)),
                      published_at=datetime.fromtimestamp(pdf.stat().st_mtime).strftime("%Y-%m-%d"))
        out.append(parsed)
        snapshots.append(dict(source_id="AMAC", url=it["url"], fetched_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                              published_at=parsed.get("published_at"), http_status=200,
                              content_sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),
                              parser_version=PARSER_VERSION, storage_path=str(pdf),
                              rows=len(parsed.get("rows", [])), note=it["title"]))
        if progress:
            progress(idx + 1, len(items), it["title"])
    market = build_market_frames(out)
    _json(OUT_DIR / "market.json", dict(generated_at=datetime.now().isoformat(timespec="seconds"),
                                        reports=out, market=market["profile"]))
    return dict(items=out, market=market, snapshots=snapshots)


def build_market_frames(items: list[dict]) -> dict:
    """把月报解析结果转成市场分类、官方合计、旧结构三张 DataFrame。"""
    import pandas as pd

    six_rows, legacy_rows, total_rows = [], [], []
    for it in items:
        if not it.get("stat_date"):
            continue
        base = dict(stat_date=it["stat_date"], source="AMAC", format=it.get("format", "closed_open"),
                    source_url=it.get("url"), published_at=it.get("published_at"))
        total = None
        by_code = {}
        for row in it.get("rows", []):
            code = row["category_code"]
            by_code[code] = row
            if code == "ALL":
                total = row
        if total is None:
            continue
        money = by_code.get("MMF")
        total_rows.append(dict(base, fund_count=total["fund_count"], share_count=0,
                               aum_yi=total["aum_yi"], shares_yi=total["shares_yi"],
                               manager_count=it.get("manager_count"),
                               non_money_aum_yi=round(total["aum_yi"] - (money["aum_yi"] if money else 0), 2)))
        if it.get("format") == "six_category":
            for code in ("EQUITY", "HYBRID", "BOND", "MMF", "FOF", "OTHER"):
                if code not in by_code:
                    continue
                row = by_code[code]
                six_rows.append(dict(base, category_code=code, fund_count=row["fund_count"],
                                     share_count=0, aum_yi=row["aum_yi"],
                                     shares_yi=row["shares_yi"], is_subtotal=0))
            # QDII 是“其他基金”的其中项，已包含在 OTHER 中；不单独入一级分类，避免重复加总
        else:
            for code in ("CLOSED", "OPEN", "EQUITY", "HYBRID", "BOND", "MMF", "QDII"):
                if code not in by_code:
                    continue
                row = by_code[code]
                legacy_rows.append(dict(base, segment_code=code, fund_count=row["fund_count"],
                                        shares_yi=row["shares_yi"], aum_yi=row["aum_yi"]))
    mm = pd.DataFrame(six_rows)
    legacy = pd.DataFrame(legacy_rows)
    total = pd.DataFrame(total_rows)
    for df in (mm, legacy, total):
        if not df.empty:
            df["stat_date"] = pd.to_datetime(df["stat_date"])
            df.sort_values(["stat_date"] + (["category_code"] if df is mm else
                                            ["segment_code"] if df is legacy else []), inplace=True)
            df.reset_index(drop=True, inplace=True)
    if not total.empty:
        total["share_count"] = 0
    dates = sorted(total["stat_date"].dt.strftime("%Y-%m-%d").tolist()) if not total.empty else []
    six_dates = sorted(mm["stat_date"].dt.strftime("%Y-%m-%d").unique().tolist()) if not mm.empty else []
    return dict(market_monthly=mm, market_total=total, legacy=legacy,
                latest_stat_date=dates[-1] if dates else None,
                six_category_start=six_dates[0] if six_dates else None,
                profile=dict(period_start=dates[0] if dates else None,
                             period_end=dates[-1] if dates else None,
                             period_count=len(dates), six_category_start=six_dates[0] if six_dates else None,
                             report_count=len(items)))
