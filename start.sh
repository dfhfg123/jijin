#!/usr/bin/env bash
# 一键启动：后端 (8000) + 前端 (默认 5173，可用 FRONT_PORT 覆盖)
set -e
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
  echo "未找到 .venv，请先创建：python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt"
  exit 1
fi

echo "→ 启动后端 http://127.0.0.1:8000"
(cd backend && exec ../.venv/bin/python -m uvicorn app.main:app --port 8000) &
BACK=$!

if [ ! -d "frontend/node_modules" ]; then
  echo "→ 安装前端依赖"
  (cd frontend && npm install)
fi

FRONT_PORT="${FRONT_PORT:-5173}"
echo "→ 启动前端 http://127.0.0.1:${FRONT_PORT}"
(cd frontend && exec npm run dev -- --port "${FRONT_PORT}") &
FRONT=$!

trap 'kill $BACK $FRONT 2>/dev/null' EXIT INT TERM
wait
