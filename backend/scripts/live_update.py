#!/usr/bin/env python3
"""真实数据一键采集：AMAC 官方月报 + 东方财富样本 → 新数据版本。

用法：
  ../.venv/bin/python backend/scripts/live_update.py                  # 采集并激活
  ../.venv/bin/python backend/scripts/live_update.py --preview        # 只预览，不切版本
  ../.venv/bin/python backend/scripts/live_update.py --no-activate    # 生成版本但不切
  ../.venv/bin/python backend/scripts/live_update.py --limit 300 --amac-months 45
  ../.venv/bin/python backend/scripts/live_update.py --force-bulk --force-deep
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.pipeline.live.runner import preview_live, run_live_update  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="真实数据采集并生成新版本")
    ap.add_argument("--limit", type=int, default=1200, help="样本主产品数量（默认 1200）")
    ap.add_argument("--amac-months", type=int, default=90, help="AMAC 月报回溯期数（默认 90）")
    ap.add_argument("--preview", action="store_true", help="只构建预览，不写版本")
    ap.add_argument("--no-activate", action="store_true", help="生成版本但不切换生效")
    ap.add_argument("--force-bulk", action="store_true", help="忽略当日批量缓存，强制重抓")
    ap.add_argument("--force-deep", action="store_true", help="忽略逐只缓存，强制重抓")
    args = ap.parse_args()

    if args.preview:
        out = preview_live(limit=args.limit, amac_months=args.amac_months,
                           force_bulk=args.force_bulk, force_deep=args.force_deep)
        print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
        return 0

    run_id = run_live_update(trigger="cli", activate=not args.no_activate,
                             limit=args.limit, amac_months=args.amac_months,
                             force_bulk=args.force_bulk, force_deep=args.force_deep)
    print(f"run_id={run_id}")
    print("查看进度：curl -s localhost:8000/api/data/runs/{run_id} | jq")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
