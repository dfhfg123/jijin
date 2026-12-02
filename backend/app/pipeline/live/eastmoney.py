"""东方财富 / 天天基金产品数据采集。

用途：
- 基金名录、全量最新净值、基金公司规模、新发基金（批量端点，较快）
- 单只基金净值曲线、季度规模/申赎、经理、费率（逐只端点，必须限流）

注意：逐只端点不是官方披露接口，仅作为产品级明细来源；生产环境应替换为
持牌数据商（Wind/Choice/iFinD/聚源）或官方 EID 的授权数据。
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from app.config import LIVE_DIR
from app.pipeline.live.http import EM_HEADERS, Fetcher

PARSER_VERSION = "em-live-1"
OUT_DIR = LIVE_DIR / "eastmoney"
DEEP_DIR = OUT_DIR / "deep"
BULK_DIR = OUT_DIR / "bulk"
CST = timezone(timedelta(hours=8))


def _json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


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


def _ms_date(ms) -> str | None:
    try:
        return datetime.fromtimestamp(int(ms) / 1000, tz=CST).strftime("%Y-%m-%d")
    except Exception:
        return None


def _quarter_date(label: str) -> str | None:
    direct = re.search(r"(\d{4}-\d{2}-\d{2})", str(label))
    if direct:
        return direct.group(1)
    m = re.search(r"(\d{4})\D+(\d)\s*季度", str(label))
    if not m:
        return None
    y, q = int(m.group(1)), int(m.group(2))
    month = {1: 3, 2: 6, 3: 9, 4: 12}.get(q)
    if not month:
        return None
    import calendar
    return f"{y:04d}-{month:02d}-{calendar.monthrange(y, month)[1]:02d}"


def parse_pingzhong(text: str, code: str) -> dict:
    def load(name, default):
        try:
            raw = js_value(text, name)
            return json.loads(raw) if raw else default
        except Exception:
            return default

    nav_raw = load("Data_netWorthTrend", [])
    accum_raw = load("Data_ACWorthTrend", [])
    accum = {int(x[0]): float(x[1]) for x in accum_raw if isinstance(x, list) and len(x) >= 2 and x[1] is not None}
    points = []
    for p in nav_raw[-2400:]:
        try:
            d = _ms_date(p["x"])
            y = float(p["y"])
            if d and y > 0:
                points.append([d, round(y, 4), round(accum.get(int(p["x"]), y), 4)])
        except Exception:
            continue
    scale_raw = load("Data_fluctuationScale", {"categories": [], "series": []})
    scale = []
    cats = scale_raw.get("categories") or []
    series = scale_raw.get("series") or []
    for label, item in zip(cats, series):
        d = _quarter_date(label)
        try:
            y = float(item.get("y"))
        except Exception:
            y = None
        if d and y and y > 0:
            scale.append([d, round(y, 4)])
    managers = load("Data_currentFundManager", [])
    name = re.search(r'var\s+fS_name\s*=\s*"([^"]*)"', text)
    return dict(code=code, name=name.group(1) if name else None,
                nav=points, scale=scale,
                managers=[m.get("name") for m in managers if isinstance(m, dict) and m.get("name")],
                latest_nav=points[-1][1] if points else None,
                latest_accum=points[-1][2] if points else None,
                latest_nav_date=points[-1][0] if points else None)


def fetch_pingzhong(code: str, fetcher: Fetcher) -> dict:
    r = fetcher.get(f"https://fund.eastmoney.com/pingzhongdata/{code}.js",
                    headers=EM_HEADERS, timeout=30)
    text = r.content.decode("utf-8-sig", errors="ignore")
    return parse_pingzhong(text, code)


def parse_gmbd(text: str, code: str) -> dict:
    rows = re.findall(
        r"<tr><td>(\d{4}-\d{2}-\d{2})</td><td[^>]*>([^<]*)</td><td[^>]*>([^<]*)</td>"
        r"<td[^>]*>([^<]*)</td><td[^>]*>([^<]*)</td><td[^>]*>([^<]*)</td></tr>", text)

    def f(x):
        x = (x or "").strip()
        if x in ("", "---", "—"):
            return None
        try:
            return float(x.replace(",", "").replace("%", ""))
        except Exception:
            return None

    quarters = []
    for d, sub, red, sh, aum, chg in rows:
        # gmbd 偶尔把「成立以来」或临时公告日当作数据行，只保留标准季末，避免污染季度面板。
        if d[5:] not in ("03-31", "06-30", "09-30", "12-31"):
            continue
        quarters.append(dict(date=d, subscribe_yi=f(sub), redeem_yi=f(red),
                             shares_yi=f(sh), aum_yi=f(aum), aum_change=f(chg)))
    quarters.sort(key=lambda x: x["date"])
    return dict(code=code, quarters=quarters[-24:])


def fetch_gmbd(code: str, fetcher: Fetcher) -> dict:
    r = fetcher.get("https://fundf10.eastmoney.com/FundArchivesDatas.aspx",
                    params={"type": "gmbd", "mode": 0, "code": code},
                    headers=EM_HEADERS, timeout=30)
    return parse_gmbd(r.text, code)


def fetch_xq_basic(code: str) -> dict:
    import akshare as ak
    df = ak.fund_individual_basic_info_xq(symbol=code)
    vals = dict(zip(df["item"].astype(str), df["value"].astype(str)))
    return dict(code=code, name=vals.get("基金名称"), full_name=vals.get("基金全称"),
                inception=vals.get("成立时间"), company=vals.get("基金公司"),
                manager_person=vals.get("基金经理"), fund_type=vals.get("基金类型"),
                latest_aum=vals.get("最新规模"))


def _fee_pct(text: str) -> float | None:
    m = re.search(r"([\d.]+)\s*%", str(text))
    return float(m.group(1)) if m else None


def fetch_fee(code: str) -> dict:
    import akshare as ak
    df = ak.fund_fee_em(symbol=code, indicator="运作费用")
    if df is None or df.empty:
        return {}
    vals = [str(v) for v in df.iloc[0].tolist()]
    out = {}
    for i, v in enumerate(vals):
        if v == "管理费率" and i + 1 < len(vals):
            out["mgmt_fee"] = _fee_pct(vals[i + 1])
        if v == "托管费率" and i + 1 < len(vals):
            out["custody_fee"] = _fee_pct(vals[i + 1])
        if v == "销售服务费率" and i + 1 < len(vals):
            out["sales_service_fee"] = _fee_pct(vals[i + 1])
    return out


def deep_path(code: str) -> Path:
    return DEEP_DIR / f"{code}.json"


def fetch_deep_one(code: str, fetcher: Fetcher, force: bool = False) -> dict:
    path = deep_path(code)
    if path.exists() and not force:
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
            if old.get("nav") and old.get("fetched_at"):
                return old
        except Exception:
            pass
    out = dict(code=code, fetched_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
               parser_version=PARSER_VERSION)
    for key, fn in (("pingzhong", lambda: fetch_pingzhong(code, fetcher)),
                    ("gmbd", lambda: fetch_gmbd(code, fetcher))):
        try:
            out[key] = fn()
        except Exception as exc:
            out[key] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    for key, fn in (("basic", lambda: fetch_xq_basic(code)), ("fee", lambda: fetch_fee(code))):
        try:
            out[key] = fn()
        except Exception as exc:
            out[key] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    _json(path, out)
    return out


def load_deep_codes(codes: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for code in codes:
        p = deep_path(code)
        if p.exists():
            try:
                out[code] = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
    return out


# ---------------------------------------------------------------------------
# 批量端点
# ---------------------------------------------------------------------------
def _bulk_dir() -> Path:
    d = BULK_DIR / date.today().strftime("%Y-%m-%d")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _snapshot(source_id: str, url: str, path: Path, rows: int, note: str) -> dict:
    return dict(source_id=source_id, url=url, fetched_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                published_at=date.today().strftime("%Y-%m-%d"), http_status=200,
                content_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                parser_version=PARSER_VERSION, storage_path=str(path), rows=rows, note=note)


def fetch_bulk(force: bool = False) -> dict:
    """批量抓取，结果按日期缓存为 CSV，重复执行不重复请求。"""
    import akshare as ak
    d = _bulk_dir()
    specs = [
        ("fund_names", "fund_name_em", "https://fund.eastmoney.com/js/fundcode_search.js", "基金名录"),
        ("latest_nav", "fund_open_nav_em", "https://fund.eastmoney.com/", "全量最新净值"),
        ("company_aum", "fund_aum_em", "https://fund.eastmoney.com/Company/home", "基金公司规模"),
        ("new_funds", "fund_new_found_em", "https://fund.eastmoney.com/", "新发基金"),
        ("manager_map", "fund_manager_em", "https://fund.eastmoney.com/", "基金经理-基金映射"),
    ]
    frames, snapshots = {}, []
    for name, fn_name, url, note in specs:
        path = d / f"{name}.csv"
        if path.exists() and not force:
            df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
        else:
            fn = getattr(ak, fn_name)
            df = fn()
            df.to_csv(path, index=False, encoding="utf-8-sig")
        frames[name] = df
        snapshots.append(_snapshot("EASTMONEY", url, path, len(df), note))
    return dict(frames=frames, snapshots=snapshots, asof=d.name)


def latest_nav_date(nav: pd.DataFrame) -> str | None:
    for c in nav.columns:
        m = re.match(r"(\d{4}-\d{2}-\d{2})-单位净值", str(c))
        if m:
            return m.group(1)
    return None
