"""指标计算层：把清洗后的原始表加工为看板直接消费的指标表。

所有口径集中在本模块实现，API 层不做二次计算，保证前端、导出、研究报告
看到的是同一套数字（可追溯、可复算）。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.config import CATEGORY_MASTER

MONEY = {c[0] for c in CATEGORY_MASTER if c[4] == 1}
CAT_NAME = {c[0]: c[1] for c in CATEGORY_MASTER}
SUB_NAME = {c[0]: c[1] for c in CATEGORY_MASTER}


def _d(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).dt.strftime("%Y-%m-%d")


def market_monthly_facts(mm: pd.DataFrame) -> pd.DataFrame:
    df = mm.copy()
    df["stat_date"] = _d(df["stat_date"])
    for c in ("fund_count", "share_count", "aum_yi", "shares_yi"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    for c, default in (("format", "six_category"), ("is_subtotal", 0), ("source_url", None),
                       ("published_at", None), ("source", "未标注")):
        if c not in df:
            df[c] = default
    return df[["stat_date", "category_code", "fund_count", "share_count", "aum_yi", "shares_yi",
               "source", "format", "is_subtotal", "source_url", "published_at"]]


def _market_total_from_official(total: pd.DataFrame, mmf: pd.DataFrame) -> pd.DataFrame:
    """官方全市场合计表：AMAC 直接披露总数，不从分类加总推导。"""
    df = total.copy()
    df["stat_date"] = _d(df["stat_date"])
    for c in ("fund_count", "share_count", "aum_yi", "shares_yi", "manager_count",
              "non_money_aum_yi"):
        if c not in df:
            df[c] = np.nan
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c, default in (("format", "six_category"), ("source_url", None),
                       ("published_at", None)):
        if c not in df:
            df[c] = default
    df = df.sort_values("stat_date").reset_index(drop=True)
    # 旧口径合计表没有非货规模时，用最新可得六分类结构回填
    mm = mmf.copy()
    mm["stat_date"] = _d(mm["stat_date"])
    non_money = mm[~mm["category_code"].isin(MONEY)].groupby("stat_date")["aum_yi"].sum()
    df["non_money_aum_yi"] = df["non_money_aum_yi"].fillna(df["stat_date"].map(non_money))
    df["mom_aum_pct"] = df["aum_yi"].pct_change() * 100
    df["yoy_aum_pct"] = df["aum_yi"].pct_change(12) * 100
    return df[["stat_date", "fund_count", "share_count", "aum_yi", "shares_yi", "manager_count",
               "non_money_aum_yi", "mom_aum_pct", "yoy_aum_pct", "format", "source_url",
               "published_at"]]


def market_total_facts(mmf: pd.DataFrame, official: pd.DataFrame | None = None) -> pd.DataFrame:
    if official is not None and not official.empty:
        return _market_total_from_official(official, mmf)
    df = mmf[mmf["is_subtotal"].fillna(0).astype(int) == 0].groupby("stat_date", as_index=False).agg(
        fund_count=("fund_count", "sum"),
        share_count=("share_count", "sum"),
        aum_yi=("aum_yi", "sum"),
        shares_yi=("shares_yi", "sum"),
    )
    non_money = mmf[(~mmf["category_code"].isin(MONEY)) & (mmf["is_subtotal"].fillna(0).astype(int) == 0)] \
        .groupby("stat_date", as_index=False)["aum_yi"].sum()
    non_money.columns = ["stat_date", "non_money_aum_yi"]
    df = df.merge(non_money, on="stat_date", how="left")
    df["manager_count"] = 0  # 由 fund 层补充
    df = df.sort_values("stat_date").reset_index(drop=True)
    df["mom_aum_pct"] = df["aum_yi"].pct_change() * 100
    df["yoy_aum_pct"] = df["aum_yi"].pct_change(12) * 100
    df["format"] = "six_category"
    df["source_url"] = None
    df["published_at"] = None
    return df


def fund_monthly_facts(fm: pd.DataFrame) -> pd.DataFrame:
    df = fm.copy()
    df["stat_date"] = _d(df["stat_date"])
    df = df.sort_values(["share_id", "stat_date"]).reset_index(drop=True)
    prev_shares = df.groupby("share_id")["shares_yi"].shift(1)
    prev_nav = df.groupby("share_id")["nav_accum"].shift(1)
    df["net_inflow_yi"] = ((df["shares_yi"] - prev_shares) * prev_nav).round(4)
    if "net_inflow_yi_src" in df:
        df["net_inflow_yi"] = pd.to_numeric(df["net_inflow_yi_src"], errors="coerce").fillna(df["net_inflow_yi"])
    df["net_inflow_yi"] = df["net_inflow_yi"].fillna(0.0)
    for c, default in (("period_type", "month"), ("subscribe_yi", np.nan),
                       ("redeem_yi", np.nan), ("flow_method", "份额变动×期初复权净值")):
        if c not in df:
            df[c] = default
    cols = ["stat_date", "share_id", "fund_id", "aum_yi", "shares_yi", "nav", "nav_accum",
            "net_inflow_yi", "period_type", "subscribe_yi", "redeem_yi", "flow_method"]
    if "share_code" in df:
        cols.append("share_code")
    return df[cols]


def manager_rank_facts(fmf: pd.DataFrame, funds: pd.DataFrame) -> pd.DataFrame:
    merged = fmf.merge(funds[["fund_id", "manager_id", "category_code"]], on="fund_id", how="left")
    merged = merged.dropna(subset=["manager_id"])
    merged["non_money"] = np.where(merged["category_code"].isin(MONEY), 0.0, merged["aum_yi"])
    g = merged.groupby(["stat_date", "manager_id"], as_index=False).agg(
        aum_yi=("aum_yi", "sum"),
        non_money_aum_yi=("non_money", "sum"),
        fund_count=("fund_id", "nunique"),
        share_count=("share_id", "nunique"),
    )
    totals = g.groupby("stat_date")["aum_yi"].transform("sum")
    g["market_share_pct"] = (g["aum_yi"] / totals * 100).round(3)
    g = g.sort_values(["stat_date", "non_money_aum_yi"], ascending=[True, False])
    g["rank"] = g.groupby("stat_date").cumcount() + 1
    prev = g[["stat_date", "manager_id", "rank"]].copy()
    prev["next_date"] = prev.groupby("manager_id")["stat_date"].shift(-1)
    prev = prev.rename(columns={"rank": "prev_rank"})[["next_date", "manager_id", "prev_rank"]]
    g = g.merge(prev, left_on=["stat_date", "manager_id"], right_on=["next_date", "manager_id"], how="left")
    g = g.drop(columns=["next_date"])
    g["prev_rank"] = g["prev_rank"].fillna(g["rank"])
    g["rank_change"] = (g["prev_rank"] - g["rank"]).astype(int)  # 正数=排名上升
    for c in ("aum_yi", "non_money_aum_yi"):
        g[c] = g[c].round(4)
    return g[["stat_date", "manager_id", "aum_yi", "non_money_aum_yi", "fund_count",
              "share_count", "rank", "prev_rank", "rank_change", "market_share_pct"]]


def manager_category_mix(fmf: pd.DataFrame, funds: pd.DataFrame, stat_date: str) -> pd.DataFrame:
    d = fmf[fmf["stat_date"] == stat_date]
    m = d.merge(funds[["fund_id", "manager_id", "category_code"]], on="fund_id", how="left")
    g = m.groupby(["manager_id", "category_code"], as_index=False).agg(
        aum_yi=("aum_yi", "sum"), fund_count=("fund_id", "nunique"))
    g.insert(0, "stat_date", stat_date)
    g["aum_yi"] = g["aum_yi"].round(4)
    return g


def fund_perf_facts(nav: pd.DataFrame, fmf: pd.DataFrame, funds: pd.DataFrame,
                    stat_date: str) -> pd.DataFrame:
    """区间收益 / 年化波动 / 最大回撤 / 同类排名。

    口径（详见 docs/metric-spec.md）：
      - 收益基于**复权累计净值** nav_accum；区间起点取该日或之前最近可得净值
      - 年化波动 = 周收益标准差 × sqrt(52)，窗口 1 年
      - 最大回撤 = 1 年窗口内 (值 / 期间最高值 - 1) 的最小值
      - 同类 = 同一二级分类（sub_category），同区间、同截止日排序
    """
    if nav.empty:
        return pd.DataFrame()
    raw = nav.pivot_table(index="nav_date", columns="share_code", values="nav_accum", aggfunc="last")
    raw.index = pd.to_datetime(raw.index)
    raw = raw.sort_index()
    end = pd.Timestamp(stat_date)
    raw = raw[raw.index <= end]
    if raw.empty:
        return pd.DataFrame()
    # 统一到日频网格后前值填充，消除各份额披露日不一致带来的对齐误差
    grid = pd.date_range(raw.index.min(), end, freq="D")
    p = raw.reindex(raw.index.union(grid)).sort_index().ffill().reindex(grid)
    latest = p.iloc[-1]

    def value_at(ts: pd.Timestamp) -> pd.Series:
        sub = p[p.index <= ts]
        return sub.iloc[-1] if len(sub) else pd.Series(index=p.columns, dtype=float)

    first = p.apply(lambda col: col.dropna().iloc[0] if col.notna().any() else np.nan)
    targets = {
        "ret_1m": end - pd.DateOffset(months=1),
        "ret_3m": end - pd.DateOffset(months=3),
        "ret_6m": end - pd.DateOffset(months=6),
        "ret_1y": end - pd.DateOffset(months=12),
        "ret_ytd": pd.Timestamp(year=end.year - 1, month=12, day=31),
    }
    out = pd.DataFrame(index=p.columns)
    for col, ts in targets.items():
        out[col] = (latest / value_at(ts) - 1) * 100
    out["ret_since_inception"] = (latest / first - 1) * 100
    out["latest_nav"] = latest

    weekly = p.resample("W-FRI").last()
    window = weekly.tail(53)
    if len(window) >= 8:
        rets = window.pct_change().replace([np.inf, -np.inf], np.nan)
        out["ann_vol_1y"] = rets.std() * np.sqrt(52) * 100
    else:
        out["ann_vol_1y"] = np.nan
    if len(window) >= 2:
        dd = window / window.cummax() - 1
        out["max_drawdown_1y"] = dd.min() * 100
    else:
        out["max_drawdown_1y"] = np.nan

    out = out.reset_index()
    meta = fmf[["share_id", "fund_id", "share_code"]].drop_duplicates("share_code")
    out = out.merge(meta, on="share_code", how="inner")
    out = out.merge(funds[["fund_id", "fund_name", "category_code", "sub_category"]], on="fund_id", how="left")
    out["peer_group"] = out["sub_category"].fillna("未细分")
    out["stat_date"] = stat_date

    for col in ("ret_1m", "ret_3m", "ret_6m", "ret_1y", "ret_ytd", "ret_since_inception",
                "ann_vol_1y", "max_drawdown_1y"):
        out[col] = pd.to_numeric(out[col], errors="coerce").round(4)

    parts = []
    for _, part in out.groupby("peer_group"):
        part = part.copy()
        for period in ("ret_1m", "ret_3m", "ret_6m", "ret_1y", "ret_ytd"):
            valid = part[period].notna()
            part[f"rank_{period}"] = part[period].rank(ascending=False, method="min").where(valid)
            part[f"count_{period}"] = int(valid.sum())
        parts.append(part)
    out = pd.concat(parts, ignore_index=True) if parts else out

    out["peer_rank"] = out["rank_ret_1y"]
    out["peer_count"] = out["count_ret_1y"]
    out["peer_percentile"] = np.where(
        out["peer_count"] > 0,
        (1 - (out["peer_rank"] - 1) / out["peer_count"].clip(lower=1)) * 100, np.nan).round(2)
    cols = ["stat_date", "fund_id", "share_id", "ret_1m", "ret_3m", "ret_6m", "ret_1y", "ret_ytd",
            "ret_since_inception", "ann_vol_1y", "max_drawdown_1y", "peer_group", "peer_rank",
            "peer_count", "peer_percentile"]
    return out[cols]


def category_contribution_facts(mmf: pd.DataFrame) -> pd.DataFrame:
    """规模变动与贡献率。

    贡献率_i = 类别 i 规模变化 / 全市场同类区间规模变化 × 100%
    注：当全市场变化为负时，贡献率的符号解释需要调整（见 docs/metric-spec.md），
    前端会同时展示“变化量”“变化率”“贡献率”三列，避免误读。
    """
    dates = sorted(mmf["stat_date"].unique())
    if len(dates) < 2:
        return pd.DataFrame()
    latest = dates[-1]
    prev_year_end = [d for d in dates if d[:4] < latest[:4]]
    spans = [("mom", dates[-2], latest)]
    if len(dates) >= 13:
        spans.append(("yoy", dates[-13], latest))
    if prev_year_end:
        spans.append(("ytd", prev_year_end[-1], latest))
    rows = []
    for ptype, start, end in spans:
        s = mmf[mmf["stat_date"] == start].set_index("category_code")["aum_yi"]
        e = mmf[mmf["stat_date"] == end].set_index("category_code")["aum_yi"]
        total_delta = float(e.sum() - s.sum())
        for cat in sorted(set(s.index) | set(e.index)):
            a0, a1 = float(s.get(cat, 0.0)), float(e.get(cat, 0.0))
            delta = a1 - a0
            rows.append(dict(
                period_type=ptype, period_start=start, period_end=end, category_code=cat,
                aum_start=round(a0, 2), aum_end=round(a1, 2), delta_aum=round(delta, 2),
                contribution_pct=round(delta / total_delta * 100, 3) if total_delta else None,
                growth_pct=round(delta / a0 * 100, 3) if a0 else None,
            ))
    return pd.DataFrame(rows)


def build_all(clean: dict[str, pd.DataFrame], stat_date: str,
              market_total: pd.DataFrame | None = None,
              extras: dict[str, pd.DataFrame] | None = None) -> dict[str, pd.DataFrame]:
    mmf = market_monthly_facts(clean["market_monthly"])
    fmf = fund_monthly_facts(clean["fund_monthly"])
    funds = clean["funds"]
    managers = clean["managers"]
    shares = clean["shares"]

    # fund_monthly_facts 保留 share_code，供业绩计算对齐
    fmf_sc = fmf

    total = market_total_facts(mmf, market_total)
    rank = manager_rank_facts(fmf, funds)
    official_managers = pd.to_numeric(total["manager_count"], errors="coerce")
    mapped = total["stat_date"].map(rank.groupby("stat_date")["manager_id"].nunique()).fillna(0)
    total["manager_count"] = official_managers.where(official_managers > 0, mapped).fillna(0).astype(int)

    perf = fund_perf_facts(clean["nav"], fmf_sc, funds, stat_date)
    mix = manager_category_mix(fmf, funds, stat_date)
    contrib = category_contribution_facts(mmf)

    mgr = managers.rename(columns={"manager_name": "manager_name"})[
        ["manager_id", "manager_name", "short_name", "established_date"]].copy()
    mgr["established_date"] = mgr["established_date"].dt.strftime("%Y-%m-%d")

    fund_cols = ["fund_id", "fund_code", "fund_name", "category_code", "sub_category",
                 "manager_id", "manager_name", "inception_date", "is_index", "region", "status"]
    for c in ("full_name", "manager_person"):
        if c in funds:
            fund_cols.append(c)
    fund_dim = funds[fund_cols].copy()
    fund_dim["inception_date"] = fund_dim["inception_date"].dt.strftime("%Y-%m-%d")
    fund_dim["is_money_market"] = fund_dim["category_code"].isin(MONEY).astype(int)
    # 管理人名称以 dim_manager 为准（避免源表名称不一致）
    fund_dim = fund_dim.drop(columns=["manager_name"]).merge(
        mgr[["manager_id", "manager_name"]], on="manager_id", how="left")
    fund_dim["manager_name"] = fund_dim["manager_name"].fillna("未披露管理人")

    share_cols = ["share_id", "fund_id", "share_code", "share_name", "share_class",
                  "mgmt_fee", "custody_fee", "sales_service_fee", "subscription_fee",
                  "redemption_fee"]
    for c in ("currency", "is_backend"):
        if c in shares:
            share_cols.append(c)
    share_dim = shares[share_cols].copy()

    issues = clean["issues"].copy()
    for c in ("issue_start", "issue_end", "establish_date"):
        if c in issues:
            issues[c] = issues[c].dt.strftime("%Y-%m-%d")
    issues["manager_id"] = issues["fund_id"].map(dict(zip(fund_dim["fund_id"], fund_dim["manager_id"])))
    issues["category_code"] = issues["fund_id"].map(dict(zip(fund_dim["fund_id"], fund_dim["category_code"])))
    issues = issues[["issue_id", "fund_id", "share_code", "manager_id", "category_code",
                     "issue_start", "issue_end", "establish_date", "raised_amount_yi", "status"]]

    nav_dim = clean["nav"].copy()
    nav_dim["nav_date"] = nav_dim["nav_date"].dt.strftime("%Y-%m-%d")
    nav_dim["share_id"] = "S" + nav_dim["share_code"].astype(str)
    nav_cols = ["share_id", "nav_date", "nav_accum"]
    for c in ("nav_unit", "source"):
        if c in nav_dim:
            nav_cols.append(c)
    nav_dim = nav_dim[nav_cols].drop_duplicates(["share_id", "nav_date"])

    out = {
        "fact_market_monthly": mmf,
        "fact_market_total_monthly": total,
        "fact_fund_monthly": fmf,
        "fact_fund_nav": nav_dim,
        "fact_fund_perf": perf,
        "fact_manager_rank": rank,
        "fact_manager_category_mix": mix,
        "fact_category_contribution": contrib,
        "dim_manager": mgr,
        "dim_fund": fund_dim,
        "dim_share_class": share_dim,
        "fact_issue": issues,
    }
    for k, v in (extras or {}).items():
        if v is not None and not v.empty:
            out[k] = v
    return out
