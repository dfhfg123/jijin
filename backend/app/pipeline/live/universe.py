"""从批量名录/净值构造基金主产品与份额类别，并选出深度跟踪样本。

基金数量口径：
- 官方 AMAC 14,760 只（主产品口径，剔除已清盘）
- 东财 25,000+ 份额类别；按「公司 + 规范化基础名称」归并后约 12,800 个主产品
- 本模块的 tracked 样本是主动选择的代表性样本，不等于全市场，也不用于首页总数
"""
from __future__ import annotations

import hashlib
import re

import pandas as pd

TYPE_RULES = [
    ("货币型", "MMF", "MMF_PLAIN"),
    ("FOF", "FOF", "FOF_BALANCED"),
    ("QDII", "OTHER", "OT_OTHER"),
    ("REIT", "OTHER", "OT_REITS"),
    ("股票型", "EQUITY", "EQ_ACTIVE"),
    ("指数型-股票", "EQUITY", "EQ_PASSIVE"),
    ("指数型-债券", "BOND", "BD_LONG"),
    ("指数型", "EQUITY", "EQ_PASSIVE"),
    ("混合型", "HYBRID", "HY_FLEX"),
    ("债券型", "BOND", "BD_LONG"),
]

SUB_RULES = [
    ("偏股", "HY_PARTIAL_EQ"), ("灵活", "HY_FLEX"), ("平衡", "HY_BALANCED"),
    ("偏债", "HY_PARTIAL_BOND"), ("长期纯债", "BD_LONG"), ("短期纯债", "BD_SHORT"),
    ("混合一级", "BD_MIX_L1"), ("混合二级", "BD_MIX_L2"),
    ("被动指数", "EQ_PASSIVE"), ("增强指数", "EQ_ENHANCED"), ("普通股票", "EQ_ACTIVE"),
    ("偏股", "FOF_EQUITY"), ("偏债", "FOF_BOND"), ("均衡", "FOF_BALANCED"),
    ("商品", "OT_COMMODITY"), ("REIT", "OT_REITS"),
]

QUOTA = {"EQUITY": 300, "HYBRID": 300, "BOND": 250, "MMF": 100, "FOF": 100, "OTHER": 150}


def manager_id(name: str) -> str:
    return "M" + hashlib.md5((name or "未披露").encode("utf-8")).hexdigest()[:6].upper()


def short_manager(name: str) -> str:
    return re.sub(r"(基金管理有限公司|基金管理公司|基金管理股份公司|资产管理有限公司|资产管理公司)$", "", name or "")


def classify(fund_type: str, name: str) -> tuple[str, str, str, int]:
    t = str(fund_type or "")
    n = str(name or "")
    code, sub = "OTHER", "OT_OTHER"
    for key, c, s in TYPE_RULES:
        if key in t:
            code, sub = c, s
            break
    for key, s in SUB_RULES:
        if key in t:
            sub = s
            break
    region = "境内"
    if "QDII" in t or "QDII" in n or "美元" in n:
        region = "QDII"
    elif "港股" in n:
        region = "港股通"
    is_index = int(any(k in (t + n) for k in ("指数", "ETF", "联接")))
    return code, sub, region, is_index


def normalize_base(name: str) -> str:
    s = str(name or "").strip()
    s = re.sub(r"[（(](后端|前端)[）)]", "", s)
    s = re.sub(r"(美元现汇|美元现钞|人民币|美元|港币)$", "", s)
    s = re.sub(r"(A类|B类|C类|D类|E类|F类|H类|I类|R类|Y类|O类)$", "", s)
    s = re.sub(r"(?<=[\u4e00-\u9fa5）)])([A-Z])$", "", s)
    return s.strip()


def share_class(name: str) -> tuple[str, int, str]:
    n = str(name or "")
    if "(后端)" in n or "（后端）" in n:
        return "后端", 1, "CNY"
    m = re.search(r"([A-Z])(?:类)?$", n)
    cls = m.group(1) if m else "主"
    currency = "USD" if "美元" in n else ("HKD" if "港币" in n else "CNY")
    return cls, 0, currency


def build_universe(frames: dict[str, pd.DataFrame], limit: int = 1200) -> dict:
    names = frames["fund_names"].copy()
    nav = frames["latest_nav"].copy()
    managers = frames["manager_map"].copy()

    names["基金代码"] = names["基金代码"].astype(str).str.zfill(6)
    nav["基金代码"] = nav["基金代码"].astype(str).str.zfill(6)
    managers["现任基金代码"] = managers["现任基金代码"].astype(str).str.zfill(6)
    company = (managers.groupby("现任基金代码")["所属公司"]
               .agg(lambda s: s.value_counts().index[0]).to_dict())
    mgr_people = managers.groupby("现任基金代码")["姓名"].agg(lambda s: " ".join(dict.fromkeys(s))).to_dict()
    active = set(nav["基金代码"])
    names = names[names["基金代码"].isin(active)].copy()
    nav = nav.drop_duplicates("基金代码").set_index("基金代码")

    groups: dict[tuple, dict] = {}
    for _, r in names.iterrows():
        code = r["基金代码"]
        name = str(r["基金简称"]).strip()
        typ = str(r["基金类型"]).strip()
        comp = company.get(code) or "未披露管理人"
        base = normalize_base(name)
        key = (comp, base)
        g = groups.setdefault(key, dict(company=comp, base=base, codes=[], names={}, types={},
                                        managers={}, category=None, sub=None, region="境内",
                                        is_index=0))
        g["codes"].append(code)
        g["names"][code] = name
        g["types"][code] = typ
        g["managers"][code] = mgr_people.get(code, "")

    rows, shares = [], []
    for (comp, base), g in groups.items():
        codes = sorted(g["codes"], key=lambda c: (0 if share_class(g["names"][c])[0] == "A" else 1, c))
        rep = codes[0]
        typ = g["types"].get(rep, "")
        cat, sub, region, is_index = classify(typ, g["names"].get(rep, base))
        mgr = manager_id(comp)
        full = base
        rows.append(dict(fund_id="F" + rep, fund_code=rep, fund_name=full, category=cat,
                         category_code=cat, sub_category=sub, manager_id=mgr, manager_name=comp,
                         short_name=short_manager(comp), inception_date=None, is_index=is_index,
                         region=region, status="存续", company=comp,
                         manager_person=g["managers"].get(rep, ""),
                         share_codes=",".join(codes), share_count=len(codes)))
        for c in codes:
            sc, is_backend, currency = share_class(g["names"][c])
            shares.append(dict(share_code=c, fund_code=rep, share_name=g["names"][c],
                               share_class=sc, is_backend=is_backend, currency=currency))
    groups_df = pd.DataFrame(rows)
    shares_df = pd.DataFrame(shares)
    tracked = select_tracked(groups_df, limit)
    tracked_codes = set(tracked["fund_code"])
    tracked_shares = shares_df[shares_df["fund_code"].isin(tracked_codes)].copy()
    manager_df = (tracked[["manager_id", "manager_name", "short_name"]]
                  .drop_duplicates("manager_id").rename(columns={"short_name": "short_name"}))
    return dict(groups=groups_df, tracked=tracked, shares=tracked_shares,
                managers=manager_df, latest_nav=nav, latest_nav_date=_latest_date(nav),
                universe_master_count=int(len(groups_df)),
                universe_share_count=int(len(names)))


def _latest_date(nav: pd.DataFrame) -> str | None:
    for c in nav.columns:
        m = re.match(r"(\d{4}-\d{2}-\d{2})-单位净值", str(c))
        if m:
            return m.group(1)
    return None


def select_tracked(groups: pd.DataFrame, limit: int) -> pd.DataFrame:
    """先保证管理人覆盖，再按分类配额填充；确定性排序，便于复现。"""
    if groups.empty:
        return groups
    g = groups.sort_values(["category_code", "fund_code"]).reset_index(drop=True)
    picked: list[int] = []
    seen_company = set()
    company_cap = max(1, int(limit * 0.55))
    # 1) 每个公司先取一只，保证同业对比有样本
    for idx, r in g.iterrows():
        if r["company"] in seen_company or len(picked) >= company_cap:
            continue
        seen_company.add(r["company"])
        picked.append(idx)
    # 2) 按分类配额填充；先补稀缺类别，避免公司覆盖阶段被债券/权益占满
    total_quota = sum(QUOTA.values())
    target = {cat: max(1, int(limit * quota / total_quota)) for cat, quota in QUOTA.items()}
    counts = g.loc[picked, "category_code"].value_counts().to_dict() if picked else {}
    for cat in ("MMF", "FOF", "OTHER", "EQUITY", "HYBRID", "BOND"):
        if cat not in target:
            continue
        need = max(0, target[cat] - counts.get(cat, 0))
        if need <= 0:
            continue
        pool = g[(g["category_code"] == cat) & (~g.index.isin(picked))].index.tolist()
        add = pool[:min(need, max(0, limit - len(picked)))]
        picked.extend(add)
        counts[cat] = counts.get(cat, 0) + len(add)
        if len(picked) >= limit:
            break
    # 3) 仍不足则按分类/代码补齐
    if len(picked) < limit:
        rest = g[~g.index.isin(picked)].index.tolist()
        picked.extend(rest[: limit - len(picked)])
    out = g.loc[sorted(dict.fromkeys(picked))].copy()
    return out.reset_index(drop=True)
