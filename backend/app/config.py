"""全局配置与路径定义。"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(os.environ.get("FUND_DASH_ROOT", Path(__file__).resolve().parents[2]))
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
INCOMING_DIR = RAW_DIR / "incoming"
LIVE_DIR = RAW_DIR / "live"
PROCESSED_DIR = DATA_DIR / "processed"
DB_PATH = Path(os.environ.get("FUND_DASH_DB", PROCESSED_DIR / "dashboard.db"))

SAMPLE_TAG = "样例数据（模拟生成）"
APP_NAME = "公募基金市场研究驾驶舱"
APP_NAME_EN = "Public Fund Intelligence Dashboard"

# 规范化的基金一级分类（与官方行业统计口径对齐，互斥、可加总）
CATEGORY_MASTER = [
    # code, name, level, parent, is_money_market
    ("EQUITY", "股票型基金", 1, None, 0),
    ("HYBRID", "混合型基金", 1, None, 0),
    ("BOND", "债券型基金", 1, None, 0),
    ("MMF", "货币市场型基金", 1, None, 1),
    ("FOF", "基金中基金(FOF)", 1, None, 0),
    ("OTHER", "其他基金", 1, None, 0),
    # 二级分类
    ("EQ_PASSIVE", "被动指数型", 2, "EQUITY", 0),
    ("EQ_ACTIVE", "普通股票型", 2, "EQUITY", 0),
    ("EQ_ENHANCED", "增强指数型", 2, "EQUITY", 0),
    ("HY_FLEX", "灵活配置型", 2, "HYBRID", 0),
    ("HY_BALANCED", "平衡混合型", 2, "HYBRID", 0),
    ("HY_PARTIAL_EQ", "偏股混合型", 2, "HYBRID", 0),
    ("HY_PARTIAL_BOND", "偏债混合型", 2, "HYBRID", 0),
    ("BD_LONG", "中长期纯债型", 2, "BOND", 0),
    ("BD_SHORT", "短期纯债型", 2, "BOND", 0),
    ("BD_MIX_L1", "混合债券型一级", 2, "BOND", 0),
    ("BD_MIX_L2", "混合债券型二级", 2, "BOND", 0),
    ("MMF_PLAIN", "普通货币型", 2, "MMF", 1),
    ("FOF_EQUITY", "偏股型FOF", 2, "FOF", 0),
    ("FOF_BOND", "偏债型FOF", 2, "FOF", 0),
    ("FOF_BALANCED", "均衡型FOF", 2, "FOF", 0),
    ("OT_COMMODITY", "商品型", 2, "OTHER", 0),
    ("OT_REITS", "公募REITs", 2, "OTHER", 0),
    ("OT_ABS", "其他-结构化", 2, "OTHER", 0),
]

CATEGORY_ALIASES = {
    "股票型": "EQUITY",
    "股票基金": "EQUITY",
    "股票型基金": "EQUITY",
    "混合型": "HYBRID",
    "混合基金": "HYBRID",
    "混合型基金": "HYBRID",
    "债券型": "BOND",
    "债券基金": "BOND",
    "债券型基金": "BOND",
    "货币型": "MMF",
    "货币市场型": "MMF",
    "货币市场基金": "MMF",
    "货币基金": "MMF",
    "货币市场型基金": "MMF",
    "QDII": "OTHER",  # 与 AMAC 六分类「其他基金（其中 QDII）」对齐；区域另记 region='QDII'
    "QDII基金": "OTHER",
    "FOF": "FOF",
    "基金中基金": "FOF",
    "基金中基金(FOF)": "FOF",
    "其他": "OTHER",
    "其他基金": "OTHER",
    "商品型": "OTHER",
    "REITs": "OTHER",
}

# 数据质量规则严重度
SEVERITY_ERROR = "error"
SEVERITY_WARN = "warn"
SEVERITY_INFO = "info"
