#!/usr/bin/env python
"""接口冒烟测试：对运行中的后端逐项校验关键接口与字段。

用法：
    # 先启动后端
    .venv/bin/python backend/scripts/smoke_test.py
    .venv/bin/python backend/scripts/smoke_test.py --base http://127.0.0.1:8000
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request

CHECKS: list[tuple[str, list[str]]] = [
    ("/api/health", ["status", "stat_period"]),
    ("/api/meta", ["stat_dates", "categories", "version"]),
    ("/api/assumptions", ["notes", "disclaimer"]),
    ("/api/market/overview", ["kpis", "structure", "trend", "sample"]),
    ("/api/market/dynamics", ["category_growth", "new_established"]),
    ("/api/market/contribution", ["total_delta", "items"]),
    ("/api/market/structure", ["items"]),
    ("/api/market/managers", ["items"]),
    ("/api/research/category-trend", ["structure_item"]),
    ("/api/research/category-compare", ["structure", "contribution", "trend", "flow"]),
    ("/api/research/market-flow", ["items", "period"]),
    ("/api/research/insight?scenario=market", ["bullets", "title"]),
    ("/api/research/insight?scenario=category", ["bullets"]),
    ("/api/research/insight?scenario=manager", ["bullets"]),
    ("/api/research/insight?scenario=peer", ["bullets"]),
    ("/api/funds?page=1&size=5", ["items", "total"]),
    ("/api/funds/F003995", ["fund", "perf", "nav", "shares", "caliber"]),
    ("/api/funds/F003995/nav", ["points"]),
    ("/api/issues?tab=issued", ["issued"]),
    ("/api/issues?tab=established", ["issued"]),
    ("/api/issues?scope=market", ["issued", "established"]),
    ("/api/issues?scope=sample", ["issued", "established"]),
    ("/api/issues/analysis", ["monthly", "category_summary", "top_products", "summary"]),
    ("/api/managers?page=1&size=5", ["items"]),
    ("/api/managers/M001", ["manager", "history", "funds", "category_mix"]),
    ("/api/compare/funds?ids=F003995,F004000", ["items", "series", "comparable"]),
    ("/api/compare/managers?ids=M001,M002", ["items"]),
    ("/api/search/funds?q=" + urllib.parse.quote("易方达"), ["items"]),
    ("/api/data/sources", ["items", "layers"]),
    ("/api/data/versions", ["items"]),
    ("/api/data/quality", ["checks", "quality"]),
    ("/api/data/runs", ["items"]),
    ("/api/data/raw-files", ["items"]),
    ("/api/data/profile", []),
    ("/api/data/freshness", ["checks", "overall"]),
    ("/api/reports/notes", ["items"]),
    ("/api/ai/status", ["enabled", "configured", "model", "prompt_version"]),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    args = ap.parse_args()

    def first_ids(path: str) -> list[str]:
        try:
            with urllib.request.urlopen(args.base + path, timeout=30) as resp:
                body = json.loads(resp.read().decode())
            return [x.get("fund_id") or x.get("manager_id") for x in body.get("items", [])][:2]
        except Exception:
            return []

    # 样例库与真实库的 ID 不同，冒烟测试按当前生效版本动态取样本，避免硬编码。
    fids = first_ids("/api/funds?page=1&size=2")
    mids = first_ids("/api/managers?page=1&size=2")
    checks = [c for c in CHECKS if "F003995" not in c[0] and "M001" not in c[0]]
    if fids:
        checks += [(f"/api/funds/{fids[0]}", ["fund", "perf", "nav", "shares", "caliber"]),
                   (f"/api/funds/{fids[0]}/nav", ["points"])]
        if len(fids) > 1:
            checks.append((f"/api/compare/funds?ids={','.join(fids)}", ["items", "series", "comparable"]))
    if mids:
        checks.append((f"/api/managers/{mids[0]}", ["manager", "history", "funds", "category_mix"]))
        if len(mids) > 1:
            checks.append((f"/api/compare/managers?ids={','.join(mids)}", ["items"]))
    checks += [("/api/data/coverage", ["items"]), ("/api/data/reconciliation", ["items"]),
               ("/api/data/legacy", ["items"]), ("/api/data/latest", ["items", "total"])]

    ok = fail = 0
    for path, keys in checks:
        url = args.base + path
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:
                body = json.loads(resp.read().decode())
                missing = [k for k in keys if k not in body and not (isinstance(body, list) and not keys)]
                if missing:
                    print(f"FAIL {path} 缺少字段 {missing}")
                    fail += 1
                else:
                    print(f"OK   {path}")
                    ok += 1
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL {path} {exc}")
            fail += 1

    print(f"\n通过 {ok} / 失败 {fail}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
