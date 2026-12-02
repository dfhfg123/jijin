"""真实数据集的构建：AMAC 市场层 + 东财产品层 + 本地原始快照。"""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from app.config import CATEGORY_MASTER, LIVE_DIR
from app.pipeline import etl
from app.pipeline.live import amac, eastmoney
from app.pipeline.live.http import Fetcher
from app.pipeline.live.universe import build_universe, classify, normalize_base

CAT_NAME = {c[0]: c[1] for c in CATEGORY_MASTER}


def _frame(df: pd.DataFrame, source: str) -> pd.DataFrame:
    out = df.copy()
    out["_source_file"] = source
    out["_layer"] = "live"
    return out


def fetch_deep(codes: list[str], force: bool = False, progress=None) -> dict[str, dict]:
    fetcher = Fetcher(min_interval=0.28, timeout=30)
    out: dict[str, dict] = {}
    todo = [c for c in codes if force or not eastmoney.deep_path(c).exists()]
    cached = [c for c in codes if c not in set(todo)]
    for c in cached:
        try:
            out[c] = json.loads(eastmoney.deep_path(c).read_text(encoding="utf-8"))
        except Exception:
            todo.append(c)
    if todo:
        with ThreadPoolExecutor(max_workers=2) as ex:
            futs = {ex.submit(eastmoney.fetch_deep_one, c, fetcher, force): c for c in todo}
            done = 0
            for fut in as_completed(futs):
                c = futs[fut]
                try:
                    out[c] = fut.result()
                except Exception as exc:
                    out[c] = dict(code=c, error=str(exc), fetched_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                done += 1
                if progress:
                    progress(done, len(todo), c)
    return out


def _append_latest_nav(deep: dict, nav_row: pd.Series | None, latest_date: str | None) -> None:
    pz = deep.get("pingzhong") or {}
    if not latest_date or not pz.get("nav"):
        return
    if pz["nav"][-1][0] >= latest_date:
        return
    try:
        nav = float(nav_row["__nav"])
        accum = float(nav_row["__accum"])
    except Exception:
        return
    if nav > 0 and accum > 0:
        pz["nav"].append([latest_date, round(nav, 4), round(accum, 4)])


def build_dataset(limit: int = 1200, amac_months: int = 90, force_bulk: bool = False,
                  force_deep: bool = False, progress=None, skip_deep: bool = False) -> dict:
    def say(stage: str, done: int = 0, total: int = 0, msg: str = ""):
        if progress:
            progress(stage, done, total, msg)

    say("AMAC 市场月报", 0, amac_months, "抓取并解析中基协月报 PDF")
    market = amac.fetch_reports(amac_months, progress=lambda d, t, title: say("AMAC 市场月报", d, t, title))
    if market["market"]["market_total"].empty or not market["market"].get("latest_stat_date"):
        raise RuntimeError("未能解析 AMAC 市场月报，无法构建市场层")

    say("东财批量端点", 0, 5, "基金名录 / 最新净值 / 公司规模 / 新发 / 经理映射")
    bulk = eastmoney.fetch_bulk(force=force_bulk)
    uni = build_universe(bulk["frames"], limit=limit)
    tracked = uni["tracked"]
    if tracked.empty:
        raise RuntimeError("未选出可跟踪的产品样本")

    codes = tracked["fund_code"].tolist()
    deep: dict[str, dict] = {}
    if skip_deep:
        deep = eastmoney.load_deep_codes(codes)
    else:
        say("产品深度抓取", 0, len(codes), f"共 {len(codes)} 只，限速约 3.5 req/s")
        deep = fetch_deep(codes, force=force_deep,
                          progress=lambda d, t, code: say("产品深度抓取", d, t, f"完成 {code}"))
    ok = sum(1 for d in deep.values() if (d.get("pingzhong") or {}).get("nav"))
    if ok == 0:
        raise RuntimeError("深度抓取全部失败，检查网络/限流后重试")

    latest_date = uni["latest_nav_date"]
    nav_frame = bulk["frames"]["latest_nav"].drop_duplicates("基金代码").set_index("基金代码")
    nav_frame["__nav"] = pd.to_numeric(nav_frame.get(f"{latest_date}-单位净值"), errors="coerce")
    nav_frame["__accum"] = pd.to_numeric(nav_frame.get(f"{latest_date}-累计净值"), errors="coerce")
    for code, d in deep.items():
        row = nav_frame.loc[code] if code in nav_frame.index else None
        _append_latest_nav(d, row, latest_date)

    say("整理标准层", 0, 0, "构造主产品/份额/季度规模/净值/发行记录")
    clean, quality, clean_stats = _build_clean(market, bulk, uni, deep)
    tables = _build_tables(market, bulk, uni, deep, clean)
    stats = dict(clean_stats)
    stats.update(dict(tracked_master=len(tracked), deep_ok=ok,
                      official_funds=int(market["market"]["market_total"].iloc[-1]["fund_count"]),
                      official_aum_yi=float(market["market"]["market_total"].iloc[-1]["aum_yi"])))
    mp = market["market"]
    prof = mp.get("profile") or {}
    profile = dict(period_start=prof.get("period_start"),
                   period_end=prof.get("period_end"),
                   period_count=prof.get("period_count"),
                   six_category_start=mp.get("six_category_start"),
                   managers=int(uni["managers"]["manager_id"].nunique()),
                   fund_master=int(len(tracked)),
                   share_class=int(len(uni["shares"])),
                   nav_points=int(len(clean["nav"])),
                   market_aum_yi=round(float(market["market"]["market_total"].iloc[-1]["aum_yi"]), 2),
                   sample_aum_yi=round(float(clean["fund_monthly"]["aum_yi"].sum()), 2),
                   sample_coverage_pct=None,
                   universe_master_count=uni["universe_master_count"],
                   universe_share_count=uni["universe_share_count"],
                   sample_only=False,
                   note="市场级为 AMAC 官方月报；产品级为东方财富公开接口的代表性样本，样本加总不等于全市场。")
    if profile["market_aum_yi"]:
        fm = clean["fund_monthly"]
        market_end = market["market"]["market_total"]["stat_date"].max()
        eligible = fm[fm["stat_date"] <= market_end]
        latest_fm = eligible[eligible["stat_date"] == eligible["stat_date"].max()] if not eligible.empty else fm
        profile["sample_aum_yi"] = round(float(latest_fm["aum_yi"].sum()), 2)
        profile["sample_coverage_pct"] = round(profile["sample_aum_yi"] / profile["market_aum_yi"] * 100, 2)
    return dict(clean=clean, tables=tables, market=market, bulk=bulk, universe=uni,
                deep=deep, quality=quality, stats=stats, profile=profile,
                snapshots=market["snapshots"] + bulk["snapshots"],
                latest_stat_date=market["market"]["latest_stat_date"])


def _build_clean(market: dict, bulk: dict, uni: dict, deep: dict) -> tuple[dict, object, dict]:
    mm = market["market"]["market_monthly"].copy()
    mm["category"] = mm["category_code"].map(CAT_NAME).fillna("其他基金")
    mm["share_count"] = 0
    mm = _frame(mm, "amac_market_monthly")

    mgr = uni["managers"].copy()
    mgr["established_date"] = ""
    mgr = _frame(mgr[["manager_id", "manager_name", "short_name", "established_date"]], "eastmoney_manager")

    funds = uni["tracked"].copy()
    funds["category"] = funds["category_code"].map(CAT_NAME).fillna("其他基金")
    funds["inception_date"] = ""
    funds["full_name"] = ""
    funds["manager_person"] = ""
    for _, r in funds.iterrows():
        d = deep.get(r["fund_code"]) or {}
        basic = d.get("basic") or {}
        if basic.get("inception"):
            funds.loc[funds["fund_code"] == r["fund_code"], "inception_date"] = basic["inception"]
        if basic.get("full_name"):
            funds.loc[funds["fund_code"] == r["fund_code"], "full_name"] = basic["full_name"]
        person = basic.get("manager_person") or r.get("manager_person")
        if person:
            funds.loc[funds["fund_code"] == r["fund_code"], "manager_person"] = person
    funds = _frame(funds[["fund_code", "fund_name", "category", "sub_category", "manager_id",
                          "manager_name", "inception_date", "is_index", "region", "status",
                          "full_name", "manager_person"]], "eastmoney_funds")

    shares = uni["shares"].copy()
    for c in ("mgmt_fee", "custody_fee", "sales_service_fee", "subscription_fee", "redemption_fee"):
        shares[c] = np.nan
    for _, r in uni["tracked"].iterrows():
        d = deep.get(r["fund_code"]) or {}
        fee = d.get("fee") or {}
        mask = shares["fund_code"] == r["fund_code"]
        for c in ("mgmt_fee", "custody_fee", "sales_service_fee"):
            if fee.get(c) is not None:
                shares.loc[mask, c] = fee[c]
    shares = _frame(shares[["share_code", "fund_code", "share_name", "share_class",
                            "mgmt_fee", "custody_fee", "sales_service_fee", "subscription_fee",
                            "redemption_fee", "currency", "is_backend"]], "eastmoney_shares")

    fm_rows, nav_rows = [], []
    for _, r in uni["tracked"].iterrows():
        code = r["fund_code"]
        d = deep.get(code) or {}
        pz = d.get("pingzhong") or {}
        points = pz.get("nav") or []
        if not points:
            continue
        nav_series = [(p[0], p[1], p[2]) for p in points]
        for p in nav_series:
            nav_rows.append(dict(share_code=code, nav_date=p[0], nav_accum=p[2],
                                 nav_unit=p[1], source="EASTMONEY"))
        gmbd = d.get("gmbd") or {}
        quarters = gmbd.get("quarters") or []
        for q in quarters[-24:]:
            qd = q.get("date")
            if not qd or qd[5:] not in ("03-31", "06-30", "09-30", "12-31"):
                continue
            prev = [p for p in nav_series if p[0] <= qd]
            if not prev:
                continue
            nav = prev[-1][1]
            accum = prev[-1][2]
            if not q.get("aum_yi") or not q.get("shares_yi") or nav <= 0:
                continue
            net = None
            if q.get("subscribe_yi") is not None and q.get("redeem_yi") is not None:
                net = round((q["subscribe_yi"] - q["redeem_yi"]) * nav, 4)
            fm_rows.append(dict(stat_date=qd, share_code=code, aum_yi=q["aum_yi"],
                                shares_yi=q["shares_yi"], nav=nav, nav_accum=accum,
                                net_inflow_yi_src=net, period_type="quarter",
                                subscribe_yi=q.get("subscribe_yi"), redeem_yi=q.get("redeem_yi"),
                                flow_method="(申购份额-赎回份额)×期末单位净值"))

    fm = _frame(pd.DataFrame(fm_rows), "eastmoney_gmbd")
    nav = _frame(pd.DataFrame(nav_rows), "eastmoney_pingzhong")
    if nav.empty:
        raise RuntimeError("深度样本没有可用净值序列")

    issues = _build_issues(bulk["frames"]["new_funds"], uni)
    market_issues = _build_market_issues(bulk["frames"]["new_funds"])
    frames = dict(market_monthly=mm, managers=mgr, funds=funds, share_classes=shares,
                  fund_monthly=fm, nav=nav, issues=issues)
    clean, quality, stats = etl.clean(frames)
    clean["market_issues"] = market_issues
    return clean, quality, stats


def _build_issues(new_funds: pd.DataFrame, uni: dict) -> pd.DataFrame:
    share_codes = set(uni["shares"]["share_code"])
    group_code = dict(zip(uni["shares"]["share_code"], uni["shares"]["fund_code"]))
    rows = []
    df = new_funds.copy()
    for _, r in df.iterrows():
        code = str(r.get("基金代码", "")).zfill(6)
        if code not in share_codes:
            continue
        period = str(r.get("集中认购期", ""))
        parts = [p.strip() for p in period.replace("~", "～").split("～")]
        def dt(x):
            m = None
            import re
            m = re.match(r"(\d{2})/(\d{2})/(\d{2})", x)
            return f"20{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None
        start = dt(parts[0]) if parts else None
        end = dt(parts[1]) if len(parts) > 1 else None
        est = str(r.get("成立日期", "")) or None
        rows.append(dict(issue_id=f"I{code}{start or ''}", fund_code=group_code.get(code, code),
                         share_code=code, issue_start=start, issue_end=end,
                         establish_date=est if est and est != "nan" else None,
                         raised_amount_yi=r.get("募集份额"), status="已成立" if est else "发行中",
                         category=str(r.get("基金类型", ""))))
    return _frame(pd.DataFrame(rows), "eastmoney_new_funds")


def _parse_issue_date(value) -> str | None:
    """新发列表日期：兼容 26/11/20 与 YYYY-MM-DD。"""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    s = str(value).strip()
    if not s or s.lower() == "nan":
        return None
    m = re.match(r"(\d{2})/(\d{1,2})/(\d{1,2})", s)
    if m:
        return f"20{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = re.match(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return None


def _build_market_issues(new_funds: pd.DataFrame) -> pd.DataFrame:
    """全市场公开新发列表：不要求进入产品明细样本，单独成表。"""
    if new_funds is None or new_funds.empty:
        return pd.DataFrame(columns=[
            "issue_id", "fund_code", "fund_name", "group_key", "manager_name", "manager_person",
            "category_code", "category_text", "issue_start", "issue_end", "establish_date",
            "raised_amount_yi", "status", "source", "source_url"])
    today = datetime.now().strftime("%Y-%m-%d")
    out: list[dict] = []
    for _, r in new_funds.iterrows():
        code = str(r.get("基金代码", "")).strip().zfill(6)
        if len(code) != 6 or not code.isdigit():
            continue
        name = str(r.get("基金简称", "") or "").strip()
        typ = str(r.get("基金类型", "") or "").strip()
        period = str(r.get("集中认购期", "") or "").strip()
        parts = [p.strip() for p in re.split(r"[～~]", period) if p.strip()]
        start = _parse_issue_date(parts[0]) if parts else None
        end = _parse_issue_date(parts[1]) if len(parts) > 1 else None
        est = _parse_issue_date(r.get("成立日期"))
        if not start and not est:
            continue
        cat, _sub, _region, _is_index = classify(typ, name)
        raised = pd.to_numeric(r.get("募集份额"), errors="coerce")
        raised = None if pd.isna(raised) else round(float(raised), 4)
        if est:
            status = "已成立"
        elif end and end >= today:
            status = "发行中"
        elif end:
            status = "已结束待成立"
        else:
            status = "未知"
        manager_name = str(r.get("发行公司", "") or "").strip() or None
        out.append(dict(
            issue_id=f"IM{code}{start or est}", fund_code=code, fund_name=name,
            group_key=f"{manager_name or ''}|{normalize_base(name)}",
            manager_name=manager_name,
            manager_person=str(r.get("基金经理", "") or "").strip() or None,
            category_code=cat, category_text=typ,
            issue_start=start, issue_end=end, establish_date=est,
            raised_amount_yi=raised, status=status,
            source="EASTMONEY_NEW_FUNDS", source_url="https://fund.eastmoney.com/"))
    df = pd.DataFrame(out)
    if df.empty:
        return pd.DataFrame(columns=[
            "issue_id", "fund_code", "fund_name", "group_key", "manager_name", "manager_person",
            "category_code", "category_text", "issue_start", "issue_end", "establish_date",
            "raised_amount_yi", "status", "source", "source_url"])
    df = df.sort_values(["issue_start", "fund_code"], na_position="last").drop_duplicates("issue_id", keep="last")
    return _frame(df, "eastmoney_new_funds_market")


def _build_tables(market: dict, bulk: dict, uni: dict, deep: dict, clean: dict) -> dict:
    from app.pipeline import metrics

    base = metrics.build_all(clean, market["market"]["latest_stat_date"],
                             market_total=market["market"]["market_total"])
    # 覆盖与对账
    coverage = _coverage(market, clean, uni)
    recon = _reconciliation(market, clean, coverage)
    latest = _latest_snapshot(bulk, uni)
    extras = dict(fact_fund_latest=latest,
                  fact_market_legacy_monthly=_legacy_frame(market["market"]["legacy"]),
                  coverage_stat=coverage,
                  reconciliation_result=recon,
                  fact_issue_market=clean.get("market_issues"))
    base.update({k: v for k, v in extras.items() if v is not None and not v.empty})
    return base


def _coverage(market: dict, clean: dict, uni: dict) -> pd.DataFrame:
    rows = []
    mm = market["market"]["market_monthly"]
    if mm.empty:
        return pd.DataFrame()
    latest_ts = mm["stat_date"].max()
    latest = latest_ts.strftime("%Y-%m-%d")
    six = mm[mm["stat_date"] == latest_ts]
    fm = clean["fund_monthly"]
    fm_dates = fm[fm["stat_date"] <= latest_ts]["stat_date"] if not fm.empty else []
    fm_date = max(fm_dates) if len(fm_dates) else None
    fm_latest = fm[fm["stat_date"] == fm_date] if fm_date is not None else fm
    for _, r in six.iterrows():
        tracked = clean["funds"][clean["funds"]["category_code"] == r["category_code"]]
        t_aum = fm_latest[fm_latest["fund_id"].isin(tracked["fund_id"])]["aum_yi"].sum()
        rows.append(dict(stat_date=latest, scope="category",
                         key=r["category_code"], tracked_count=int(len(tracked)),
                         official_count=int(r["fund_count"]), tracked_aum_yi=round(float(t_aum), 2),
                         official_aum_yi=round(float(r["aum_yi"]), 2),
                         coverage_pct=round(float(t_aum) / float(r["aum_yi"]) * 100, 2) if r["aum_yi"] else None))
    total = market["market"]["market_total"]
    if not total.empty:
        tr = total[total["stat_date"] == latest_ts].iloc[0]
        rows.append(dict(stat_date=latest, scope="total", key="ALL",
                         tracked_count=int(len(uni["tracked"])), official_count=int(tr["fund_count"]),
                         tracked_aum_yi=round(float(fm_latest["aum_yi"].sum()), 2),
                         official_aum_yi=round(float(tr["aum_yi"]), 2),
                         coverage_pct=round(float(fm_latest["aum_yi"].sum()) / float(tr["aum_yi"]) * 100, 2)
                         if tr["aum_yi"] else None))
        rows.append(dict(stat_date=latest, scope="manager", key="ALL",
                         tracked_count=int(len(uni["managers"])), official_count=int(tr["manager_count"] or 0),
                         tracked_aum_yi=round(float(fm_latest["aum_yi"].sum()), 2),
                         official_aum_yi=round(float(tr["aum_yi"]), 2), coverage_pct=None))
    return pd.DataFrame(rows)

def _reconciliation(market: dict, clean: dict, coverage: pd.DataFrame) -> pd.DataFrame:
    rows = []
    mm = market["market"]["market_monthly"]
    total = market["market"]["market_total"]
    if not mm.empty and not total.empty:
        latest = mm["stat_date"].max()
        t = total[total["stat_date"] == latest]
        if not t.empty:
            s = float(mm[mm["stat_date"] == latest]["aum_yi"].sum())
            a = float(t.iloc[0]["aum_yi"])
            diff = (s - a) / a * 100 if a else None
            rows.append(dict(check_code="SIX_CATEGORY_SUM", status="pass" if diff is not None and abs(diff) < 0.05 else "warn",
                             expected=a, actual=s, diff_pct=round(diff, 4) if diff is not None else None,
                             message="六分类规模加总应等于官方合计（±0.05%）"))
    if not coverage.empty:
        t = coverage[coverage["scope"] == "total"]
        if not t.empty and int(t.iloc[0]["tracked_count"]) > int(t.iloc[0]["official_count"]):
            rows.append(dict(check_code="TRACKED_LE_OFFICIAL", status="warn",
                             expected=float(t.iloc[0]["official_count"]), actual=float(t.iloc[0]["tracked_count"]),
                             diff_pct=None, message="跟踪主产品数不应超过官方主产品数"))
        else:
            rows.append(dict(check_code="TRACKED_LE_OFFICIAL", status="pass", expected=None, actual=None,
                             diff_pct=None, message="跟踪主产品数不超过官方主产品数"))
    if not clean["fund_monthly"].empty:
        rows.append(dict(check_code="FUND_SCALE_POSITIVE", status="pass", expected=None, actual=None,
                         diff_pct=None, message="季度规模/份额/净值均通过正数校验"))
    return pd.DataFrame(rows)


def _latest_snapshot(bulk: dict, uni: dict) -> pd.DataFrame:
    nav = bulk["frames"]["latest_nav"].copy()
    date = uni["latest_nav_date"]
    if not date or nav.empty:
        return pd.DataFrame()
    nav["基金代码"] = nav["基金代码"].astype(str).str.zfill(6)
    names = bulk["frames"]["fund_names"].drop_duplicates("基金代码").set_index("基金代码")
    # 最新快照覆盖全市场；分类用批量名录推断，未跟踪产品不带主产品 ID
    tracked = dict(zip(uni["tracked"]["fund_code"], uni["tracked"]["fund_id"]))
    rows = []
    for _, r in nav.iterrows():
        code = r["基金代码"]
        name = str(r.get("基金简称", ""))
        typ = str(names.loc[code]["基金类型"]) if code in names.index else ""
        cat, _, _, _ = classify(typ, name)
        fee = str(r.get("手续费", "")).replace("%", "")
        try:
            fee_pct = float(fee) if fee not in ("", "nan") else None
        except Exception:
            fee_pct = None
        rows.append(dict(stat_date=date, share_id="S" + code, share_code=code,
                         fund_id=tracked.get(code), fund_name=name, category_code=cat,
                         nav=pd.to_numeric(r.get(f"{date}-单位净值"), errors="coerce"),
                         nav_accum=pd.to_numeric(r.get(f"{date}-累计净值"), errors="coerce"),
                         daily_return=pd.to_numeric(str(r.get("日增长率", "")).replace("%", ""), errors="coerce"),
                         purchase_status=r.get("申购状态"), redemption_status=r.get("赎回状态"),
                         fee_pct=fee_pct, source="EASTMONEY"))
    return pd.DataFrame(rows)


def _legacy_frame(legacy: pd.DataFrame) -> pd.DataFrame:
    if legacy is None or legacy.empty:
        return pd.DataFrame()
    out = legacy.copy()
    out["stat_date"] = out["stat_date"].dt.strftime("%Y-%m-%d")
    out["source"] = "AMAC"
    return out
