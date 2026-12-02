#!/usr/bin/env python
"""一键更新：读取原始层 → 校验清洗 → 指标计算 → 生成/切换数据版本。

用法（在项目根目录）：
    .venv/bin/python backend/scripts/update_data.py            # 增量：仅处理新增/变更文件
    .venv/bin/python backend/scripts/update_data.py --preview  # 只计算差异，不写库
    .venv/bin/python backend/scripts/update_data.py --force    # 忽略哈希，强制重算
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.database import init_db  # noqa: E402
from app.pipeline import runner  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true", help="只做更新预览（差异比对）")
    ap.add_argument("--force", action="store_true", help="忽略原始文件哈希，强制重算")
    ap.add_argument("--no-activate", action="store_true", help="生成新版本但不切换生效")
    args = ap.parse_args()

    init_db()
    if args.preview:
        result = runner.preview_update()
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 0

    result = runner.run_update(mode="force" if args.force else "incremental",
                               trigger="cli", activate=not args.no_activate)
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
