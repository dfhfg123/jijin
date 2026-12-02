"""原始数据加载、校验、清洗、去重、分类映射。

分层：
  data/raw/*.csv            静态原始层（导师提供的样例 / 官方整理文件）
  data/raw/incoming/*.csv   增量层（新增一期数据、人工回补、修正文件）
两级按“业务主键”合并，后到的文件覆盖先到的记录，保证幂等。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from app.config import (
    CATEGORY_ALIASES,
    CATEGORY_MASTER,
    INCOMING_DIR,
    RAW_DIR,
    SEVERITY_ERROR,
    SEVERITY_INFO,
    SEVERITY_WARN,
)

TABLES = {
    "market_monthly": "市场月度行业统计",
    "managers": "基金管理人",
    "funds": "基金主产品",
    "share_classes": "基金份额类别",
    "fund_monthly": "基金月度规模",
    "nav": "基金净值",
    "issues": "基金发行与成立",
}

REQUIRED = {
    "market_monthly": ["stat_date", "category", "fund_count", "share_count", "aum_yi", "shares_yi"],
    "managers": ["manager_id", "manager_name"],
    "funds": ["fund_code", "fund_name", "category", "manager_name", "inception_date"],
    "share_classes": ["share_code", "fund_code", "share_class", "mgmt_fee", "custody_fee"],
    "fund_monthly": ["stat_date", "share_code", "aum_yi", "shares_yi", "nav"],
    "nav": ["share_code", "nav_date", "nav_accum"],
    "issues": ["fund_code", "issue_start", "status"],
}

CAT_CODE = {c[0]: c[0] for c in CATEGORY_MASTER}
CAT_NAME2CODE = {c[1]: c[0] for c in CATEGORY_MASTER}
SUB_NAME2CODE = {c[1]: c[0] for c in CATEGORY_MASTER}
MONEY_CATEGORIES = {c[0] for c in CATEGORY_MASTER if c[4] == 1}


class QualityLog:
    """收集清洗过程中的数据质量问题，最终写入 data_quality_issue 并在数据中心展示。"""

    def __init__(self) -> None:
        self.items: dict[str, dict] = {}

    def add(self, code: str, severity: str, rows: int, message: str, sample: str = "") -> None:
        cur = self.items.get(code)
        if cur:
            cur["affected_rows"] += int(rows)
            if sample and sample not in cur["sample"]:
                cur["sample"] = (cur["sample"] + "; " + sample)[:600]
        else:
            self.items[code] = dict(rule_code=code, severity=severity, affected_rows=int(rows),
                                    message=message, sample=sample[:600])

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame(list(self.items.values())) if self.items else pd.DataFrame(
            columns=["rule_code", "severity", "affected_rows", "message", "sample"])

    def summary(self) -> dict:
        items = list(self.items.values())
        return {
            "error": sum(1 for i in items if i["severity"] == SEVERITY_ERROR),
            "warn": sum(1 for i in items if i["severity"] == SEVERITY_WARN),
            "info": sum(1 for i in items if i["severity"] == SEVERITY_INFO),
            "issues": items,
        }


def list_raw_files() -> dict[str, list[dict]]:
    """列出各表的原始文件（静态层 + 增量层）。"""
    out: dict[str, list[dict]] = {}
    for layer, base in (("base", RAW_DIR), ("incoming", INCOMING_DIR)):
        if not base.exists():
            continue
        for table in TABLES:
            for f in sorted(base.glob(f"{table}*.csv")):
                out.setdefault(table, []).append(dict(path=f, layer=layer))
    return out


def raw_fingerprint(files: dict[str, list[dict]]) -> str:
    h = hashlib.sha256()
    for table in sorted(files):
        for item in files[table]:
            h.update(table.encode())
            h.update(item["path"].read_bytes())
    return h.hexdigest()[:16]


def load_raw(files: dict[str, list[dict]] | None = None, quality: QualityLog | None = None) -> dict[str, pd.DataFrame]:
    files = files or list_raw_files()
    quality = quality or QualityLog()
    frames: dict[str, pd.DataFrame] = {}
    for table in TABLES:
        parts = []
        for item in files.get(table, []):
            try:
                df = pd.read_csv(item["path"], dtype=str, keep_default_na=False, encoding="utf-8-sig")
            except Exception as exc:  # 文件损坏/编码异常
                quality.add(f"FILE_UNREADABLE_{table}", SEVERITY_ERROR, 1,
                            f"{item['path'].name} 无法解析，已跳过：{exc}")
                continue
            df["_source_file"] = item["path"].name
            df["_layer"] = item["layer"]
            parts.append(df)
        if not parts:
            frames[table] = pd.DataFrame()
            quality.add(f"MISSING_FILE_{table}", SEVERITY_ERROR, 0,
                        f"缺少 {TABLES[table]} 的原始文件（{table}.csv）")
            continue
        df = pd.concat(parts, ignore_index=True)
        # 静态层在前、增量层在后：drop_duplicates(keep='last') 实现“后到覆盖先到”
        frames[table] = df
        missing = [c for c in REQUIRED[table] if c not in df.columns]
        if missing:
            quality.add(f"MISSING_COLUMN_{table}", SEVERITY_ERROR, len(missing),
                        f"{TABLES[table]} 缺少必需字段：{', '.join(missing)}")
    return frames


NULL_TOKENS = {"nan", "NaN", "NAN", "None", "none", "NULL", "null", "<NA>", "N/A", "n/a", "--"}


def _clean_str(s: pd.Series) -> pd.Series:
    return s.astype(str).str.strip().replace(list(NULL_TOKENS), "")


def _to_date(s: pd.Series, quality: QualityLog, table: str, col: str) -> pd.Series:
    norm = _clean_str(s).str.replace("/", "-", regex=False).str.replace(".", "-", regex=False)
    out = pd.to_datetime(norm, errors="coerce", format="mixed")
    bad = out.isna() & norm.notna() & (norm != "")
    if bad.any():
        quality.add(f"BAD_DATE_{table}_{col}", SEVERITY_WARN, int(bad.sum()),
                    f"{TABLES[table]} 的 {col} 存在无法解析的日期，已置空",
                    sample=", ".join(map(str, norm[bad].head(3))))
    return out


def _num(s: pd.Series, quality: QualityLog, table: str, col: str) -> pd.Series:
    raw = _clean_str(s).str.replace(",", "", regex=False).str.replace("%", "", regex=False)
    out = pd.to_numeric(raw.replace("", np.nan), errors="coerce")
    bad = out.isna() & raw.notna() & (raw != "")
    if bad.any():
        quality.add(f"BAD_NUMBER_{table}_{col}", SEVERITY_WARN, int(bad.sum()),
                    f"{TABLES[table]} 的 {col} 存在非数值内容，已置空",
                    sample=", ".join(map(str, raw[bad].head(3))))
    return out


def map_category(values: pd.Series, quality: QualityLog) -> pd.Series:
    prefixes = (("QDII", "OTHER"), ("股票", "EQUITY"), ("混合", "HYBRID"),
                ("债券", "BOND"), ("货币", "MMF"), ("FOF", "FOF"), ("指数", "EQUITY"))

    def one(v: str) -> str:
        v = (v or "").strip()
        if v in CAT_NAME2CODE:
            return CAT_NAME2CODE[v]
        if v in CATEGORY_ALIASES:
            return CATEGORY_ALIASES[v]
        for prefix, code in prefixes:
            if v.upper().startswith(prefix):
                return code
        return "OTHER"

    before = _clean_str(values)
    after = before.map(one)
    known_prefix = before.map(lambda v: any(str(v).upper().startswith(p) for p, _ in prefixes))
    unknown = sorted(set(before[~before.isin(CAT_NAME2CODE) & ~before.isin(CATEGORY_ALIASES)
                               & ~known_prefix & (before != "")]))
    alias_cnt = int((~before.isin(CAT_NAME2CODE) & before.isin(CATEGORY_ALIASES)).sum())
    if alias_cnt:
        quality.add("CATEGORY_ALIAS_MAPPED", SEVERITY_INFO, alias_cnt,
                    "分类字段使用了别名写法（如“债券基金”“股票型”），已按映射表归一",
                    sample=", ".join(unknown[:5]) or "别名归一到一级分类")
    if unknown:
        quality.add("CATEGORY_UNKNOWN", SEVERITY_WARN, len(unknown),
                    "存在未登记的分类取值，已归入“其他基金”，请补充分类映射",
                    sample=", ".join(unknown[:8]))
    return after


def clean(frames: dict[str, pd.DataFrame]) -> tuple[dict[str, pd.DataFrame], QualityLog, dict]:
    """清洗 + 去重 + 分类归一。返回 (清洗后表, 质量日志, 处理统计)。"""
    q = QualityLog()
    out: dict[str, pd.DataFrame] = {}
    stats = {"input_rows": {}, "output_rows": {}, "dropped": {}}

    # ---------- 市场月度统计 ----------
    df = frames["market_monthly"].copy()
    stats["input_rows"]["market_monthly"] = len(df)
    df["stat_date"] = _to_date(df["stat_date"], q, "market_monthly", "stat_date")
    df["category_code"] = map_category(df["category"], q)
    for c in ("fund_count", "share_count", "aum_yi", "shares_yi"):
        df[c] = _num(df[c], q, "market_monthly", c)
    dup = int(df.duplicated(["stat_date", "category_code"]).sum())
    if dup:
        q.add("DUPLICATE_MARKET", SEVERITY_WARN, dup,
              "同一期同一分类存在重复上报记录，已按“后到覆盖先到”去重")
    df = df.sort_values(["_layer", "_source_file"]).drop_duplicates(["stat_date", "category_code"], keep="last")
    bad = df["stat_date"].isna() | df["aum_yi"].isna() | (df["aum_yi"] <= 0)
    if bad.any():
        q.add("INVALID_MARKET_ROW", SEVERITY_WARN, int(bad.sum()),
              "市场规模记录存在空值/非正规模，已剔除")
    df = df[~bad]
    df["fund_count"] = df["fund_count"].fillna(0).astype(int)
    df["share_count"] = df["share_count"].fillna(0).astype(int)
    out["market_monthly"] = df
    stats["output_rows"]["market_monthly"] = len(df)
    stats["dropped"]["market_monthly"] = stats["input_rows"]["market_monthly"] - len(df)

    # ---------- 管理人 ----------
    df = frames["managers"].copy()
    df["manager_id"] = _clean_str(df["manager_id"])
    df["manager_name"] = _clean_str(df["manager_name"])
    df.loc[df["manager_name"] == "", "manager_name"] = "未披露管理人"
    miss_mgr = int((frames["managers"]["manager_name"].astype(str).str.strip() == "").sum())
    if miss_mgr:
        q.add("MANAGER_NAME_MISSING", SEVERITY_WARN, miss_mgr,
              "管理人名称缺失，已占位为“未披露管理人”，建议回补源数据")
    df["established_date"] = _to_date(df["established_date"], q, "managers", "established_date")
    out["managers"] = df.drop_duplicates("manager_id", keep="last")

    # ---------- 基金主产品 ----------
    df = frames["funds"].copy()
    df["fund_code"] = _clean_str(df["fund_code"]).str.zfill(6)
    df["fund_id"] = "F" + df["fund_code"]
    df["fund_name"] = _clean_str(df["fund_name"])
    df["category_code"] = map_category(df["category"], q)
    df["sub_category"] = _clean_str(df["sub_category"]).replace("", "未细分") if "sub_category" in df else "未细分"
    df["manager_id"] = _clean_str(df["manager_id"]) if "manager_id" in df else ""
    df["manager_name"] = _clean_str(df["manager_name"]).replace("", "未披露管理人")
    df["inception_date"] = _to_date(df["inception_date"], q, "funds", "inception_date")
    df["is_index"] = _num(df.get("is_index", pd.Series(["0"] * len(df))), q, "funds", "is_index").fillna(0).astype(int)
    df["region"] = _clean_str(df.get("region", pd.Series(["境内"] * len(df)))).replace("", "境内")
    df["status"] = _clean_str(df.get("status", pd.Series(["存续"] * len(df)))).replace("", "存续")
    dup = int(df.duplicated("fund_code").sum())
    if dup:
        q.add("DUPLICATE_FUND", SEVERITY_WARN, dup, "基金主产品存在重复基金代码，已去重")
    df = df.drop_duplicates("fund_code", keep="last")
    bad = df["inception_date"].isna()
    if bad.any():
        q.add("FUND_INCEPTION_MISSING", SEVERITY_WARN, int(bad.sum()), "基金成立日期缺失，相关基金不参与区间业绩与成立时间筛选")
    out["funds"] = df

    # ---------- 份额类别 ----------
    shares = frames["share_classes"].copy()
    shares["fund_code"] = _clean_str(shares["fund_code"]).str.zfill(6)
    shares["share_code"] = _clean_str(shares["share_code"])
    shares["share_id"] = "S" + shares["share_code"]
    shares["fund_id"] = "F" + shares["fund_code"]
    for c in ("mgmt_fee", "custody_fee", "sales_service_fee", "subscription_fee", "redemption_fee"):
        if c in shares:
            shares[c] = _num(shares[c], q, "share_classes", c)
    dup = int(shares.duplicated("share_code").sum())
    if dup:
        q.add("DUPLICATE_SHARE", SEVERITY_WARN, dup, "份额类别存在重复份额代码，已去重")
    shares = shares.drop_duplicates("share_code", keep="last")
    shares = shares[shares["share_code"] != ""]
    out["shares"] = shares

    valid_funds = set(out["funds"]["fund_code"])
    orphan = ~shares["fund_code"].isin(valid_funds)
    if orphan.any():
        q.add("ORPHAN_SHARE", SEVERITY_ERROR, int(orphan.sum()),
              "份额类别找不到对应主产品（参照完整性校验失败），已剔除")
        shares = shares[~orphan]
    out["shares"] = shares

    # ---------- 月度规模 ----------
    fm = frames["fund_monthly"].copy()
    stats["input_rows"]["fund_monthly"] = len(fm)
    fm["share_code"] = _clean_str(fm["share_code"])
    fm["stat_date"] = _to_date(fm["stat_date"], q, "fund_monthly", "stat_date")
    for c in ("aum_yi", "shares_yi", "nav", "nav_accum"):
        if c in fm:
            fm[c] = _num(fm[c], q, "fund_monthly", c)
    if "nav_accum" not in fm:
        fm["nav_accum"] = fm["nav"]
    dup = int(fm.duplicated(["stat_date", "share_code"]).sum())
    if dup:
        q.add("DUPLICATE_FUND_MONTHLY", SEVERITY_WARN, dup,
              "基金月度规模存在重复记录（同一份额同一期），已按文件顺序去重")
    fm = fm.drop_duplicates(["stat_date", "share_code"], keep="last")
    bad = fm["stat_date"].isna() | (fm["aum_yi"] <= 0) | (fm["shares_yi"] <= 0) | (fm["nav"] <= 0)
    if bad.any():
        q.add("INVALID_FUND_MONTHLY", SEVERITY_ERROR, int(bad.sum()),
              "基金月度规模出现负规模/零净值等异常值，已剔除并在数据质量页标记",
              sample=", ".join(fm.loc[bad, "share_code"].astype(str).head(3)))
    fm = fm[~bad]
    orphan = ~fm["share_code"].isin(set(shares["share_code"]))
    if orphan.any():
        q.add("ORPHAN_FUND_MONTHLY", SEVERITY_ERROR, int(orphan.sum()),
              "月度规模记录找不到对应份额类别，已剔除")
        fm = fm[~orphan]
    code2fund = dict(zip(shares["share_code"], shares["fund_id"]))
    code2share = dict(zip(shares["share_code"], shares["share_id"]))
    fm["fund_id"] = fm["share_code"].map(code2fund)
    fm["share_id"] = fm["share_code"].map(code2share)
    out["fund_monthly"] = fm
    stats["output_rows"]["fund_monthly"] = len(fm)
    stats["dropped"]["fund_monthly"] = stats["input_rows"]["fund_monthly"] - len(fm)

    # ---------- 净值 ----------
    nav = frames["nav"].copy()
    stats["input_rows"]["nav"] = len(nav)
    nav["share_code"] = _clean_str(nav["share_code"])
    nav["nav_date"] = _to_date(nav["nav_date"], q, "nav", "nav_date")
    nav["nav_accum"] = _num(nav["nav_accum"], q, "nav", "nav_accum")
    nav = nav.drop_duplicates(["share_code", "nav_date"], keep="last")
    bad = nav["nav_date"].isna() | (nav["nav_accum"] <= 0)
    if bad.any():
        q.add("INVALID_NAV", SEVERITY_ERROR, int(bad.sum()),
              "净值存在非正数/缺失值，已剔除；受影响份额的区间收益记为空值而非 0",
              sample=", ".join(nav.loc[bad, "share_code"].astype(str).head(3)))
    nav = nav[~bad]
    nav = nav[nav["share_code"].isin(set(shares["share_code"]))]
    out["nav"] = nav
    stats["output_rows"]["nav"] = len(nav)
    stats["dropped"]["nav"] = stats["input_rows"]["nav"] - len(nav)

    # ---------- 发行/成立 ----------
    iss = frames["issues"].copy()
    iss["fund_code"] = _clean_str(iss["fund_code"]).str.zfill(6)
    iss["share_code"] = _clean_str(iss.get("share_code", iss["fund_code"]))
    for c in ("issue_start", "issue_end", "establish_date"):
        if c in iss:
            iss[c] = _to_date(iss[c], q, "issues", c)
    iss["raised_amount_yi"] = _num(iss.get("raised_amount_yi", pd.Series([""] * len(iss))), q, "issues", "raised_amount_yi")
    iss["status"] = _clean_str(iss.get("status", pd.Series(["已成立"] * len(iss)))).replace("", "已成立")
    iss["issue_id"] = _clean_str(iss.get("issue_id", pd.Series([""] * len(iss))))
    if (iss["issue_id"] == "").all():
        iss["issue_id"] = ["I" + str(i) for i in range(len(iss))]
    iss["issue_id"] = iss["issue_id"].where(iss["issue_id"] != "", pd.Series([f"I{i:04d}" for i in range(len(iss))], index=iss.index))
    iso_start, iso_est = iss["issue_start"], iss["establish_date"]
    bad = iso_start.isna() | ((iso_est.notna()) & (iso_est < iso_start))
    if bad.any():
        q.add("INVALID_ISSUE", SEVERITY_WARN, int(bad.sum()),
              "发行记录日期缺失或成立日早于募集开始日，已剔除")
        iss = iss[~bad]
    iss = iss[iss["fund_code"].isin(valid_funds)]
    iss["fund_id"] = "F" + iss["fund_code"]
    iss["category_code"] = map_category(iss.get("category", pd.Series([""] * len(iss))), q)
    out["issues"] = iss.drop_duplicates("issue_id", keep="last")

    return out, q, stats


def category_dim() -> pd.DataFrame:
    return pd.DataFrame([
        dict(category_code=c[0], category_name=c[1], level=c[2], parent_code=c[3], is_money_market=c[4])
        for c in CATEGORY_MASTER
    ])


def dataset_profile(frames: dict[str, pd.DataFrame]) -> dict:
    """给前端/文档用的数据集画像（用于“样例范围与限制”说明）。"""
    mm = frames["market_monthly"]
    fm = frames["fund_monthly"]
    dates = sorted(mm["stat_date"].dropna().dt.strftime("%Y-%m-%d").unique().tolist())
    latest = dates[-1] if dates else None
    latest_market = float(mm[mm["stat_date"].dt.strftime("%Y-%m-%d") == latest]["aum_yi"].sum()) if latest else 0.0
    latest_fund = float(fm[fm["stat_date"].dt.strftime("%Y-%m-%d") == latest]["aum_yi"].sum()) if latest else 0.0
    return dict(
        period_start=dates[0] if dates else None,
        period_end=latest,
        period_count=len(dates),
        managers=int(frames["managers"]["manager_id"].nunique()),
        fund_master=int(frames["funds"]["fund_id"].nunique()),
        share_class=int(frames["shares"]["share_id"].nunique()),
        nav_points=int(len(frames["nav"])),
        market_aum_yi=round(latest_market, 2),
        sample_aum_yi=round(latest_fund, 2),
        sample_coverage_pct=round(latest_fund / latest_market * 100, 2) if latest_market else None,
        sample_only=True,
        note="市场级指标为官方行业统计口径的模拟数据；产品级明细为代表性样本，覆盖率见 sample_coverage_pct。",
    )
