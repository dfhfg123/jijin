"""样例数据生成器（确定性）。

用途：在无法接入真实 AMAC / 天天基金接口时，生成结构完整、口径自洽的
代表性样例数据，使整条“原始数据 -> 清洗 -> 指标 -> 看板”链路可运行、可验收。

重要声明：
1. 本模块生成的全部数据为**模拟数据**，不代表任何真实基金、管理人的实际规模与业绩。
2. 市场级（fact_market_monthly）以“官方行业统计口径”的形态生成，规模量级贴近真实市场；
   产品级明细为代表性样本（约 600 只主产品），并不等于全市场，二者差额在
   docs/sample-data-scope.md 中说明。
3. 生成过程固定随机种子，保证任何人重复执行得到同一份数据（幂等）。
"""
from __future__ import annotations

import calendar
import csv
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from app.config import CATEGORY_MASTER, RAW_DIR

SEED = 20260930
# 产品级明细为“代表性样本”：覆盖全市场约 22% 的规模、约 9% 的产品数量
SAMPLE_FUND_MASTERS = 1200
SAMPLE_COVERAGE = 0.22
SAMPLE_TAG = "样例数据（模拟生成）"

# 一级分类：期初规模(亿元) / 期末规模(亿元) / 期初数量 / 期末数量
CATEGORY_CURVE = {
    "EQUITY": dict(aum=(24_200, 52_400), cnt=(2_180, 3_420), sub=["EQ_PASSIVE", "EQ_ACTIVE", "EQ_ENHANCED"]),
    "HYBRID": dict(aum=(45_600, 37_900), cnt=(4_160, 4_690), sub=["HY_FLEX", "HY_BALANCED", "HY_PARTIAL_EQ", "HY_PARTIAL_BOND"]),
    "BOND": dict(aum=(48_300, 81_700), cnt=(2_020, 3_010), sub=["BD_LONG", "BD_SHORT", "BD_MIX_L1", "BD_MIX_L2"]),
    "MMF": dict(aum=(105_400, 149_200), cnt=(352, 386), sub=["MMF_PLAIN"]),
    "FOF": dict(aum=(1_860, 1_420), cnt=(438, 512), sub=["FOF_EQUITY", "FOF_BOND", "FOF_BALANCED"]),
    "OTHER": dict(aum=(4_050, 11_600), cnt=(292, 905), sub=["OT_COMMODITY", "OT_REITS", "OT_ABS"]),
}

CATEGORY_CODE_NAME = {c[0]: c[1] for c in CATEGORY_MASTER}
SUB_CODE_NAME = {c[0]: c[1] for c in CATEGORY_MASTER}

MANAGERS = [
    ("易方达基金", "易方达", 2001), ("华夏基金", "华夏", 1998), ("广发基金", "广发", 2003),
    ("南方基金", "南方", 1998), ("富国基金", "富国", 1999), ("招商基金", "招商", 2002),
    ("汇添富基金", "汇添富", 2005), ("嘉实基金", "嘉实", 1999), ("博时基金", "博时", 1998),
    ("鹏华基金", "鹏华", 1998), ("工银瑞信基金", "工银瑞信", 2005), ("天弘基金", "天弘", 2004),
    ("建信基金", "建信", 2005), ("中银基金", "中银", 2004), ("兴证全球基金", "兴证全球", 2003),
    ("华安基金", "华安", 1998), ("银华基金", "银华", 2001), ("国泰基金", "国泰", 1998),
    ("景顺长城基金", "景顺长城", 2003), ("交银施罗德基金", "交银施罗德", 2005),
    ("中欧基金", "中欧", 2006), ("万家基金", "万家", 2002), ("大成基金", "大成", 1999),
    ("平安基金", "平安", 2011), ("兴业基金", "兴业", 2013), ("浦银安盛基金", "浦银安盛", 2007),
    ("永赢基金", "永赢", 2013), ("国寿安保基金", "国寿安保", 2013), ("民生加银基金", "民生加银", 2008),
    ("长城基金", "长城", 2001), ("宝盈基金", "宝盈", 2001), ("前海开源基金", "前海开源", 2013),
    ("光大保德信基金", "光大保德信", 2004), ("华商基金", "华商", 2005), ("诺安基金", "诺安", 2003),
    ("海富通基金", "海富通", 2003), ("长信基金", "长信", 2003), ("融通基金", "融通", 2001),
    ("东方基金", "东方", 2004), ("中加基金", "中加", 2013), ("鑫元基金", "鑫元", 2013),
    ("西部利得基金", "西部利得", 2011), ("信达澳亚基金", "信达澳亚", 2006), ("创金合信基金", "创金合信", 2014),
    ("红土创新基金", "红土创新", 2014), ("华泰柏瑞基金", "华泰柏瑞", 2004), ("申万菱信基金", "申万菱信", 2004),
    ("农银汇理基金", "农银汇理", 2008), ("方正富邦基金", "方正富邦", 2011), ("中信保诚基金", "中信保诚", 2005),
    ("国联安基金", "国联安", 2003), ("泰康基金", "泰康", 2015), ("摩根基金", "摩根", 2004),
    ("中庚基金", "中庚", 2015), ("睿远基金", "睿远", 2018), ("泉果基金", "泉果", 2022),
    ("兴银基金", "兴银", 2013), ("东证资管", "东方红", 2010), ("浙商基金", "浙商", 2010),
    ("汇安基金", "汇安", 2016), ("国投瑞银基金", "国投瑞银", 2002), ("华富基金", "华富", 2004),
]

THEMES = [
    "新能源产业", "科技创新", "医疗健康", "消费升级", "高端制造", "半导体", "人工智能",
    "碳中和", "数字经济", "军工", "价值精选", "成长先锋", "产业升级", "品质生活", "红利低波",
    "中证500", "沪深300", "创业板", "科创板", "港股通", "全球配置", "黄金ETF", "稳健增利",
    "信用优选", "利率债", "双债增强", "安裕回报", "睿智配置", "均衡优选", "新兴产业",
]

PERIODS: list[date] = []
for _y in range(2023, 2027):
    for _m in range(1, 13):
        if (_y, _m) > (2026, 9):
            break
        PERIODS.append(date(_y, _m, calendar.monthrange(_y, _m)[1]))

LATEST = PERIODS[-1]


def _rng(offset: int = 0) -> np.random.Generator:
    return np.random.default_rng(SEED + offset)


def _eom(d: date) -> str:
    return d.isoformat()


def _growth_path(n: int, start: float, end: float, rng: np.random.Generator,
                 noise: float = 0.006, season: float = 0.0) -> np.ndarray:
    """平滑增长路径 + 轻微季节性 + 随机游走噪声。"""
    t = np.linspace(0, 1, n)
    base = start + (end - start) * (t ** 1.08)
    walk = np.cumsum(rng.normal(0, noise, n)) * base / 12
    seas = np.sin(np.arange(n) / 12 * 2 * np.pi) * season * base
    out = base + walk + seas
    return np.round(out, 2)


def gen_market(raw_dir: Path) -> dict:
    rng = _rng(1)
    n = len(PERIODS)
    rows = []
    totals = {p.isoformat(): dict(aum=0.0, cnt=0, shr=0.0, share_cnt=0) for p in PERIODS}
    for code, spec in CATEGORY_CURVE.items():
        aum = _growth_path(n, *spec["aum"], rng=rng, noise=0.010, season=0.012 if code == "MMF" else 0.004)
        cnt = _growth_path(n, *spec["cnt"], rng=rng, noise=0.004)
        cnt = np.maximum(np.round(cnt), 1).astype(int)
        # 份额数 = 产品数 × 平均份额数（A/C/E 等）
        avg_cls = {"MMF": 1.32, "FOF": 1.45, "OTHER": 1.18}.get(code, 1.62)
        share_cnt = np.round(cnt * avg_cls * rng.normal(1.0, 0.012, n)).astype(int)
        shares_yi = np.round(aum / rng.uniform(1.02, 1.18, n), 2)  # 亿元规模 / 单位净值 ≈ 亿份
        for i, p in enumerate(PERIODS):
            rows.append(dict(
                stat_date=_eom(p), category=CATEGORY_CODE_NAME[code],
                fund_count=int(cnt[i]), share_count=int(share_cnt[i]),
                aum_yi=round(float(aum[i]), 2), shares_yi=round(float(shares_yi[i]), 2),
                source="中国证券投资基金业协会（样例模拟）",
            ))
            totals[p.isoformat()]["aum"] += float(aum[i])
            totals[p.isoformat()]["cnt"] += int(cnt[i])
            totals[p.isoformat()]["shr"] += float(shares_yi[i])
            totals[p.isoformat()]["share_cnt"] += int(share_cnt[i])

    # 注入：分类别名写法（真实原始数据常见）
    alias_map = {"BOND": "债券基金", "EQUITY": "股票型"}
    for r in rows[::37]:
        if r["category"] in ("债券型基金", "股票型基金"):
            r["category"] = alias_map["BOND" if r["category"].startswith("债券") else "EQUITY"]

    # 注入：重复行（同一期同一分类重复上报）
    dup = dict(rows[150])
    rows.insert(151, dup)

    _write_csv(raw_dir / "market_monthly.csv", rows)
    return totals


def gen_managers(raw_dir: Path) -> list[dict]:
    rng = _rng(7)
    out = []
    for i, (name, short, est) in enumerate(MANAGERS):
        out.append(dict(
            manager_id=f"M{i + 1:03d}",
            manager_name=name,
            short_name=short,
            established_date=f"{est}-01-01",
        ))
    # 注入：一家管理人名称缺失
    out[-1]["manager_name"] = ""
    _write_csv(raw_dir / "managers.csv", out)
    return out


def gen_funds(raw_dir: Path, managers: list[dict], market: dict) -> tuple[list[dict], list[dict]]:
    rng = _rng(11)
    n_master = SAMPLE_FUND_MASTERS
    latest_total_aum = market[LATEST.isoformat()]["aum"]
    target_sample_aum = latest_total_aum * SAMPLE_COVERAGE

    codes = rng.permutation(np.arange(1, 9999))[: n_master * 3]
    managers_clean = [m for m in managers if m["manager_name"]]
    mgr_weights = np.array([1.0 / (i + 1) ** 0.85 for i in range(len(managers_clean))])
    mgr_weights = mgr_weights / mgr_weights.sum()

    cat_weights = {"EQUITY": 0.28, "HYBRID": 0.30, "BOND": 0.20, "MMF": 0.06, "FOF": 0.07, "OTHER": 0.09}
    cat_keys = list(cat_weights)
    cat_p = np.array(list(cat_weights.values()))

    funds, shares = [], []
    ci = 0
    for k in range(n_master):
        cat = str(rng.choice(cat_keys, p=cat_p))
        sub = str(rng.choice(CATEGORY_CURVE[cat]["sub"]))
        mgr = managers_clean[int(rng.choice(len(managers_clean), p=mgr_weights))]
        # 成立日期：60% 集中在近 8 年，其余更早；今年成立的为“新发”
        r = rng.random()
        if r < 0.16:
            start = date(2025, 1, 1)
            days = (LATEST - start).days
        elif r < 0.52:
            start = date(2018, 1, 1)
            days = (LATEST - date(2025, 1, 1)).days
        else:
            start = date(2006, 1, 1)
            days = (date(2018, 1, 1) - start).days
        inception = start + timedelta(days=int(rng.integers(0, max(days, 2))))
        theme = THEMES[int(rng.integers(0, len(THEMES)))]
        suffix = {"EQUITY": "股票", "HYBRID": "混合", "BOND": "债券", "MMF": "货币",
                  "FOF": "混合型FOF", "OTHER": "商品"}[cat]
        fund_code = f"{int(codes[ci]):06d}"
        ci += 1
        fund_id = f"F{fund_code}"
        region = "QDII" if (cat == "EQUITY" and rng.random() < 0.10) else (
            "港股通" if cat in ("EQUITY", "HYBRID") and rng.random() < 0.12 else "境内")
        is_index = 1 if sub in ("EQ_PASSIVE", "EQ_ENHANCED") else 0
        name = f"{mgr['short_name']}{theme}{suffix}"
        fund = dict(
            fund_id=fund_id, fund_code=fund_code, fund_name=name,
            category=CATEGORY_CODE_NAME[cat], sub_category=SUB_CODE_NAME[sub],
            manager_id=mgr["manager_id"], manager_name=mgr["manager_name"],
            inception_date=inception.isoformat(), is_index=is_index,
            region=region, status="存续",
        )
        # 份额类别
        n_cls = 1 if cat in ("MMF",) else int(rng.choice([1, 2, 2, 2, 3], p=[0.16, 0.30, 0.28, 0.16, 0.10]))
        classes = ["A"] if n_cls == 1 else ["A", "C", "E", "I"][: max(n_cls, 2)]
        fee_base = {"EQUITY": 1.20, "HYBRID": 1.20, "BOND": 0.40, "MMF": 0.25, "FOF": 0.85, "OTHER": 0.80}[cat]
        for cls in classes:
            share_code = fund_code if cls == "A" else f"{fund_code}{cls}"
            sh = dict(
                share_id=f"S{share_code}", fund_code=fund_code,
                share_code=share_code, share_name=f"{name}{'' if cls == 'A' else cls}",
                share_class=cls,
                mgmt_fee=round(fee_base + float(rng.normal(0, 0.06)), 2),
                custody_fee=round(0.20 if cat in ("EQUITY", "HYBRID") else 0.10, 2),
                sales_service_fee=0.0 if cls in ("A", "I") else round(0.30 + float(rng.normal(0, 0.05)), 2),
                subscription_fee=0.0 if cls in ("C", "I") else 1.50,
                redemption_fee=0.5 if cls in ("A", "C") else 0.0,
            )
            shares.append(sh)
            fund.setdefault("share_ids", []).append(sh["share_id"])
        funds.append(fund)

    _write_csv(raw_dir / "funds.csv", [
        {k: v for k, v in f.items() if k != "share_ids"} for f in funds
    ])
    _write_csv(raw_dir / "share_classes.csv", shares)
    return funds, shares


def _nav_path(n: int, drift_annual: float, vol_annual: float, rng: np.random.Generator,
              step_days: int) -> np.ndarray:
    n_steps = n
    dt = step_days / 365.0
    mu = drift_annual * dt - 0.5 * (vol_annual ** 2) * dt
    shocks = rng.normal(mu, vol_annual * np.sqrt(dt), n_steps)
    return np.round(np.exp(np.cumsum(shocks)), 4)


CATEGORY_PERF = {
    "EQUITY": (0.07, 0.22), "HYBRID": (0.05, 0.14), "BOND": (0.035, 0.035),
    "MMF": (0.018, 0.002), "FOF": (0.045, 0.10), "OTHER": (0.09, 0.26),
}


def gen_series(raw_dir: Path, funds: list[dict], shares: list[dict], market: dict) -> None:
    rng = _rng(17)
    nav_rows: list[dict] = []
    monthly_rows: list[dict] = []
    fund_meta = {f["fund_id"]: f for f in funds}
    cat_of_share = {}
    for s in shares:
        f = next(x for x in funds if x["fund_code"] == s["fund_code"])
        cat_of_share[s["share_code"]] = f["category"]

    # 周频（近 104 周）+ 月频（更早）净值，兼顾业绩口径与数据量
    weekly_dates: list[date] = []
    d = LATEST
    while len(weekly_dates) < 105:
        weekly_dates.append(d)
        d -= timedelta(days=7)
    weekly_dates.reverse()
    early_periods = [p for p in PERIODS if p < weekly_dates[0]]

    for f in funds:
        cat_code = next(c[0] for c in CATEGORY_MASTER if c[1] == f["category"])
        drift, vol = CATEGORY_PERF[cat_code]
        drift = drift + float(rng.normal(0, 0.05))
        vol = vol * float(rng.uniform(0.8, 1.25))
        # 该基金在样本中的目标规模：按管理人+类型的权重分配
        base_aum = float(np.exp(rng.normal(1.0, 1.1))) * 12 + 0.6
        inception = date.fromisoformat(f["inception_date"])
        # 净值：以 1.0 起步，按周步进
        weeks_total = int((LATEST - inception).days / 7) + 1
        path = _nav_path(weeks_total, drift, vol, rng, 7) * 1.0
        nav_series: dict[date, float] = {}
        for i in range(weeks_total):
            nav_series[inception + timedelta(days=7 * i)] = float(path[i])
        nav_series[LATEST] = float(path[-1])
        nav_dates = sorted(nav_series)

        # 份额路径：期初份额 + 每月净申购（与规模增长相关）
        periods = [p for p in PERIODS if p >= inception]
        if not periods:
            continue
        sh0 = base_aum / max(nav_series[nav_dates[0]], 0.1)
        inflow = rng.normal(0.012, 0.05, len(periods))
        inflow[0] = 0.0
        shr_path = sh0 * np.cumprod(1 + inflow)
        for s in [x for x in shares if x["fund_code"] == f["fund_code"]]:
            fee_drag = (s["mgmt_fee"] + s["custody_fee"] + s["sales_service_fee"]) / 100.0
            scale = 0.0 if s["share_class"] == "A" else 0.35
            shr_cls = shr_path * (1 - scale)
            prev_nav = None
            prev_shr = None
            for i, p in enumerate(periods):
                # 期末最近净值
                cand = [nd for nd in nav_dates if nd <= p]
                if not cand:
                    continue
                nd = cand[-1]
                nav = nav_series[nd] * (1 - fee_drag * (max(s["sales_service_fee"], 0) * 0.0))
                nav_adj = round(nav, 4)
                shr = float(shr_cls[i])
                aum = shr * nav_adj
                inflow_yi = None
                if prev_nav is not None and prev_shr is not None:
                    inflow_yi = round((shr - prev_shr) * prev_nav, 4)
                monthly_rows.append(dict(
                    stat_date=_eom(p), share_code=s["share_code"],
                    aum_yi=round(aum, 4), shares_yi=round(shr, 4),
                    nav=nav_adj, nav_accum=nav_adj,
                ))
                prev_nav, prev_shr = nav_adj, shr
            # 周频净值（近 2 年），保留复权累计净值
            for nd in nav_dates:
                if nd < weekly_dates[0]:
                    continue
                fee_adj = nav_series[nd] * (1 - fee_drag * 0.0)
                nav_rows.append(dict(share_code=s["share_code"], nav_date=nd.isoformat(),
                                     nav=round(fee_adj, 4), nav_accum=round(fee_adj, 4)))
            # 更早的月频净值点，支持 YTD / 1 年以上区间
            for p in early_periods:
                cand = [nd for nd in nav_dates if nd <= p]
                if not cand:
                    continue
                nav_rows.append(dict(share_code=s["share_code"], nav_date=cand[-1].isoformat(),
                                     nav=round(nav_series[cand[-1]], 4), nav_accum=round(nav_series[cand[-1]], 4)))

    # 规模缩放：使产品明细样本覆盖全市场约定比例（避免单只基金规模失真）
    if monthly_rows:
        dfm = pd.DataFrame(monthly_rows)
        dfm["aum_yi"] = pd.to_numeric(dfm["aum_yi"], errors="coerce")
        dfm["shares_yi"] = pd.to_numeric(dfm["shares_yi"], errors="coerce")
        last = dfm["stat_date"].max()
        tot = float(dfm.loc[dfm["stat_date"] == last, "aum_yi"].sum())
        target = float(market[last]["aum"]) * SAMPLE_COVERAGE
        k = target / tot if tot else 1.0
        dfm["aum_yi"] = (dfm["aum_yi"] * k).round(4)
        dfm["shares_yi"] = (dfm["shares_yi"] * k).round(4)
        monthly_rows = dfm.to_dict("records")

    # 注入：3 条净值 = 0（异常），1 条净值重复报告
    for r in nav_rows[1000:1003]:
        r["nav_accum"] = 0.0
    nav_rows.append(dict(nav_rows[2000]))
    # 注入：1 条规模为负
    if monthly_rows:
        monthly_rows[500]["aum_yi"] = -1.0
    # 注入：1 条日期格式不规范
    if monthly_rows:
        monthly_rows[700]["stat_date"] = monthly_rows[700]["stat_date"].replace("-", "/")

    _write_csv(raw_dir / "nav.csv", nav_rows)
    _write_csv(raw_dir / "fund_monthly.csv", monthly_rows)


def gen_issues(raw_dir: Path, funds: list[dict]) -> None:
    rng = _rng(23)
    rows = []
    seq = 0
    for f in funds:
        inc = date.fromisoformat(f["inception_date"])
        if inc < date(2025, 1, 1):
            continue
        seq += 1
        span = int(rng.integers(14, 60))
        start = inc - timedelta(days=span)
        rows.append(dict(
            issue_id=f"I{seq:04d}",
            fund_code=f["fund_code"],
            share_code=f["fund_code"],
            manager_id=f["manager_id"],
            category=f["category"],
            issue_start=start.isoformat(),
            issue_end=(inc - timedelta(days=1)).isoformat(),
            establish_date=inc.isoformat(),
            raised_amount_yi=round(float(rng.lognormal(0.2, 1.0)), 3),
            status="已成立",
        ))
    # 若干处于发行中的产品（尚未成立）
    for i in range(12):
        f = funds[int(rng.integers(0, len(funds)))]
        start = LATEST - timedelta(days=int(rng.integers(2, 45)))
        rows.append(dict(
            issue_id=f"I9{seq + i:04d}",
            fund_code=f["fund_code"], share_code=f["fund_code"],
            manager_id=f["manager_id"], category=f["category"],
            issue_start=start.isoformat(),
            issue_end=(start + timedelta(days=25)).isoformat(),
            establish_date="",
            raised_amount_yi="",
            status="发行中",
        ))
    _write_csv(raw_dir / "issues.csv", rows)


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def generate_all(raw_dir: Path | None = None) -> dict:
    raw_dir = raw_dir or RAW_DIR
    raw_dir.mkdir(parents=True, exist_ok=True)
    totals = gen_market(raw_dir)
    managers = gen_managers(raw_dir)
    funds, shares = gen_funds(raw_dir, managers, totals)
    gen_series(raw_dir, funds, shares, totals)
    gen_issues(raw_dir, funds)
    manifest = dict(
        generated_at=date.today().isoformat(),
        tag=SAMPLE_TAG,
        periods=[PERIODS[0].isoformat(), LATEST.isoformat()],
        period_count=len(PERIODS),
        managers=len(managers),
        fund_master=len(funds),
        share_class=len(shares),
        note="模拟数据，仅用于产品功能验收与口径演示，不代表真实市场。",
    )
    (raw_dir / "MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    print(json.dumps(generate_all(), ensure_ascii=False, indent=2))
