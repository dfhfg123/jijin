#!/usr/bin/env python
"""生成样例数据（幂等，固定随机种子）。

用法（在项目根目录）：
    .venv/bin/python backend/scripts/gen_sample_data.py

产出写入 data/raw/，包括：
    market_monthly.csv, fund_master.csv, share_class.csv, fund_monthly.csv,
    fund_nav.csv, manager_master.csv, fund_issue.csv, MANIFEST.json
并注入少量脏数据用于验证清洗与质量检查链路。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.pipeline import sample_generator  # noqa: E402


def main() -> int:
    meta = sample_generator.generate_all()
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"\n原始文件目录：{ROOT / 'data' / 'raw'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
