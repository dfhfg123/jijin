"""AI 路由：状态、场景化解读与研究问答。"""
from __future__ import annotations

import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.ai import config as ai_config
from app.ai.context import ContextError
from app.ai import service as ai_service
from app.ai import chat as ai_chat
from app.ai.streaming import sse
from app.database import connect, resolve_version

router = APIRouter(prefix="/api/ai", tags=["ai"])


def db():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


class InterpretRequest(BaseModel):
    scene: str = "market"
    stat_date: str | None = None
    category: str = ""
    manager_id: str = ""
    fund_id: str = ""
    fund_ids: list[str] = Field(default_factory=list)
    period_type: str = "ytd"
    months: int = 24
    start: str = ""
    end: str = ""
    version: str | None = None


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"] = "user"
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=8)
    context: dict = Field(default_factory=dict)
    version: str | None = None


@router.get("/status")
def status():
    return ai_config.status()


@router.post("/interpret")
def interpret(body: InterpretRequest, conn: sqlite3.Connection = Depends(db)):
    v = resolve_version(conn, body.version)
    try:
        return ai_service.interpret(conn, v, body.model_dump())
    except ContextError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/chat")
def chat(body: ChatRequest, conn: sqlite3.Connection = Depends(db)):
    v = resolve_version(conn, body.version)
    messages = [m.model_dump() for m in body.messages if m.content.strip()]
    if not messages:
        raise HTTPException(422, "请提供有效问题")
    return ai_chat.chat(conn, v, {"messages": messages, "context": body.context})



@router.post("/chat/stream")
def chat_stream(body: ChatRequest, version: str | None = None):
    """SSE 流式研究问答：status / tool / delta / done。"""
    messages = [m.model_dump() for m in body.messages if m.content.strip()]
    if not messages:
        raise HTTPException(422, "请提供有效问题")

    conn = connect()
    try:
        v = resolve_version(conn, body.version or version)
    except Exception:
        conn.close()
        raise

    def gen():
        try:
            yield from ai_chat.chat_stream(conn, v, {"messages": messages, "context": body.context})
        except Exception as exc:  # noqa: BLE001 - 流内异常转为可读事件
            yield sse("error", {"message": f"AI 研究助手流式请求失败：{exc}"})
        finally:
            conn.close()

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
