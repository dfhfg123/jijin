"""FastAPI 入口。

启动：
  uvicorn app.main:app --reload --port 8000   （在 backend 目录）
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import datacenter, funds, market, reports
from app.config import APP_NAME, APP_NAME_EN, SAMPLE_TAG
from app.database import active_version, connect, init_db
from app.pipeline import sample_generator


def bootstrap() -> None:
    """首次启动时自动建库、生成样例原始数据并完成一次数据更新。"""
    init_db()
    conn = connect()
    try:
        act = active_version(conn)
    finally:
        conn.close()
    if act is None:
        has_raw = any(True for _ in (sample_generator.RAW_DIR).glob("*.csv"))
        if not has_raw:
            sample_generator.generate_all()
        from app.pipeline import runner
        runner.run_update(mode="full", trigger="bootstrap")


@asynccontextmanager
async def lifespan(app: FastAPI):
    bootstrap()
    yield


app = FastAPI(title=APP_NAME, description=f"{APP_NAME_EN} · 公募基金市场研究与产品竞争分析平台",
              version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:4173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(market.router)
app.include_router(funds.router)
app.include_router(datacenter.router)
app.include_router(reports.router)


@app.get("/api/health")
def health():
    conn = connect()
    try:
        act = active_version(conn)
        tag = ("真实数据（AMAC 官方月报 + 东方财富公开接口）" if act and not act["is_sample"] else SAMPLE_TAG)
        return dict(status="ok", app=APP_NAME, sample_tag=tag,
                    active_version=act["version_id"] if act else None,
                    stat_period=act["stat_period"] if act else None)
    finally:
        conn.close()


@app.get("/api/assumptions")
def assumptions():
    conn = connect()
    try:
        act = active_version(conn)
    finally:
        conn.close()
    return dict(
        disclaimer="本系统为市场研究与数据分析工具，不构成投资建议，不提供基金交易能力。",
        data_tag=("真实数据（市场级 AMAC 官方；产品级东方财富代表性样本）"
                  if act and not act["is_sample"] else SAMPLE_TAG),
        notes=[
            "市场级指标（规模、数量、结构、管理人数量）采用官方行业统计口径；",
            "产品级明细为代表性样本，样本规模 < 全市场规模，明细加总不等于行业总规模；",
            "基金数量按主产品（Fund Master）归并，A/C 类份额不重复计数；",
            "规模为期末披露值，非实时规模；规模增量不等于资金净流入，资金流为份额变动估算；",
            "业绩统一使用复权累计净值、同一区间与同一截止日；同类按二级分类划分；",
            "QDII/港股通为投资区域标签，不与一级分类重复加总；",
            "境内外对比未纳入本期范围，扩展时须统一币种与市场覆盖范围。",
        ],
    )
