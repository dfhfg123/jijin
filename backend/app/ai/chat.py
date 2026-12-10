"""AI 研究问答编排：白名单工具 + 最多 3 轮工具调用 + 引用校验 + 审计。"""
from __future__ import annotations

import json
import logging
import sqlite3
import time
import uuid
from types import SimpleNamespace

from app.ai.client import AIRequestError, SiliconFlowClient
from app.ai.config import get_settings
from app.ai.prompts import build_chat_messages
from app.ai.streaming import AnswerDeltaReader, parse_text_sections, sse
from app.ai.service import (_audit, _context_hash, _fallback, _parse_json_content,
                            _success)
from app.ai.tools import execute_tool, tool_defs
from app.services import query as q

log = logging.getLogger(__name__)

_MAX_TOOL_CALLS = 8
_MAX_FACTS = 120
_MAX_CONTEXT_TEXT = 80



def _clean_context(raw) -> dict:
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    for key in ("category", "manager_id", "fund_id"):
        value = raw.get(key)
        if isinstance(value, str) and value.strip() and len(value.strip()) <= _MAX_CONTEXT_TEXT:
            out[key] = value.strip()
    ids = raw.get("fund_ids")
    if isinstance(ids, list):
        cleaned = [x.strip() for x in ids if isinstance(x, str) and x.strip()][:5]
        if cleaned:
            out["fund_ids"] = cleaned
    sd = raw.get("stat_date")
    if isinstance(sd, str) and len(sd) == 10:
        out["stat_date"] = sd
    scene = raw.get("scene")
    if isinstance(scene, str) and len(scene) <= 30:
        out["scene"] = scene
    return out


def _base_ctx(conn: sqlite3.Connection, vid: str, context: dict) -> dict:
    meta = q.version_meta(conn, vid)
    sd = context.get("stat_date") or q.latest_stat_date(conn, vid)
    sample = bool(meta.get("is_sample"))
    return {
        "scene": "chat",
        "title": "AI 研究助手",
        "stat_date": sd,
        "scope": "market + sample",
        "version": {
            "version_id": meta.get("version_id") or vid,
            "label": meta.get("label"),
            "is_sample": sample,
            "created_at": meta.get("created_at"),
        },
        "facts": [],
        "fallback_bullets": [],
        "notes": [],
        "caliber": "回答只使用白名单工具返回的已落库指标；市场级为 AMAC 官方统计，产品级为东方财富代表性样本。",
        "disclaimer": ("AI 生成内容基于当前样例数据的已落库指标，仅用于演示分析流程，不构成投资建议。"
                       if sample else
                       "AI 生成内容基于当前数据版本中已落库指标；市场级为 AMAC 官方统计，产品级为东方财富代表性样本，"
                       "样本结论不代表全市场，不构成投资建议。"),
        "suggested": [],
    }


def _acc_usage(total: dict, usage: dict) -> None:
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        value = usage.get(key)
        if isinstance(value, (int, float)):
            total[key] = int(total.get(key, 0) + value)


def _absorb_facts(facts: list[dict], result, tool_name: str) -> dict[str, str]:
    """把工具内的 F1.. 重新编号为全局 F#，保证多轮工具引用不冲突。"""
    mapping: dict[str, str] = {}
    for fact in result.facts:
        if len(facts) >= _MAX_FACTS:
            break
        local_id = fact.get("fact_id")
        if not local_id:
            continue
        new_id = f"F{len(facts) + 1}"
        item = dict(fact)
        item["fact_id"] = new_id
        item["tool"] = tool_name
        facts.append(item)
        mapping[local_id] = new_id
    return mapping


def _tool_payload(result, mapping: dict[str, str]) -> dict:
    payload_facts = []
    for fact in result.facts:
        fid = mapping.get(fact.get("fact_id"))
        if not fid:
            continue
        item = dict(fact)
        item["fact_id"] = fid
        payload_facts.append(item)
    return {
        "tool": result.name,
        "ok": result.ok,
        "summary": result.summary,
        "stat_date": result.stat_date,
        "facts": payload_facts,
        "entities": result.entities,
        "notes": result.notes,
        "error": result.error or None,
    }


def _parse_args(raw) -> dict:
    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        raise ValueError("工具参数不是 JSON 对象")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("工具参数不是 JSON 对象")
    return data


def _merge_suggested(suggested: list[dict], items: list[dict]) -> None:
    seen = {(x.get("label"), x.get("path")) for x in suggested}
    for item in items or []:
        key = (item.get("label"), item.get("path"))
        if key not in seen:
            seen.add(key)
            suggested.append(item)


def _absorb_tool_call_deltas(acc: dict[int, dict], deltas: list[dict]) -> None:
    for delta in deltas or []:
        idx = delta.get("index")
        if not isinstance(idx, int):
            idx = len(acc)
        item = acc.setdefault(idx, {"id": "", "type": "function",
                                    "function": {"name": "", "arguments": ""}})
        if delta.get("id"):
            item["id"] = delta["id"]
        function = delta.get("function") or {}
        if function.get("name"):
            item["function"]["name"] += function["name"]
        if function.get("arguments"):
            item["function"]["arguments"] += function["arguments"]


def _tool_calls_from_acc(acc: dict[int, dict]) -> list[dict]:
    calls = [acc[idx] for idx in sorted(acc)]
    for i, call in enumerate(calls, 1):
        if not call.get("id"):
            call["id"] = f"call_{i}"
        if not call["function"].get("name"):
            call["function"]["name"] = "unknown"
    return calls


def _parse_final_content(content: str) -> dict:
    """流式最终内容：优先 JSON，失败时解析纯文本分段格式。"""
    try:
        return _parse_json_content(content)
    except (ValueError, json.JSONDecodeError):
        if content.lstrip().startswith("{"):
            raise
        return parse_text_sections(content)


def _chat_run(conn: sqlite3.Connection, vid: str, params: dict, *, stream: bool = False):
    """研究问答编排生成器；yield status/tool/delta/result 事件，return 最终响应。"""
    s = get_settings()
    history = params.get("messages") or []
    context = _clean_context(params.get("context") or {})
    ctx = _base_ctx(conn, vid, context)
    ctx["facts"] = []
    generation_id = f"G{uuid.uuid4().hex[:12]}"
    context_hash = _context_hash(ctx, {"messages": history, "context": context}, vid)

    if not s.configured:
        reason = "AI 未配置或未启用；研究助手暂不可用。"
        ctx["fallback_bullets"] = [{"text": "可继续使用各页面的确定性指标、场景 AI 解读或数据中心完成研究。",
                                    "basis": []}]
        resp = _fallback(ctx, reason)
        resp["tools_used"] = []
        _audit(conn, generation_id=generation_id, ctx=ctx,
               params={"messages": history, "context": context}, context_hash=context_hash,
               status="fallback", response=resp, error=reason)
        yield {"type": "result", "response": resp}
        return resp

    client = SiliconFlowClient(s)
    messages = build_chat_messages(history, context)
    facts: list[dict] = []
    used: list[dict] = []
    notes: list[str] = []
    suggested: list[dict] = []
    usage_total: dict = {}
    latency_total = 0
    parsed: dict | None = None
    pending_content = ""
    tool_calls_made = 0
    streamed_answer = False

    try:
        if stream:
            yield {"type": "status", "text": "正在理解问题并选择数据工具…"}

        for _round in range(max(1, s.max_tool_rounds)):
            if stream:
                yield {"type": "status",
                       "text": "正在检索事实…" if _round == 0 else "正在继续检索事实…"}
                started = time.perf_counter()
                reader = AnswerDeltaReader()
                content_parts: list[str] = []
                tool_acc: dict[int, dict] = {}
                last_usage: dict = {}
                for chunk in client.chat_stream(messages, tools=tool_defs(),
                                                tool_choice="auto", json_mode=False):
                    if chunk.get("usage"):
                        last_usage = chunk["usage"]
                    raw = chunk.get("content") or ""
                    if raw:
                        content_parts.append(raw)
                        text = reader.feed(raw)
                        if text:
                            streamed_answer = True
                            yield {"type": "delta", "text": text}
                    _absorb_tool_call_deltas(tool_acc, chunk.get("tool_calls") or [])
                _acc_usage(usage_total, last_usage)
                result = SimpleNamespace(
                    content="".join(content_parts),
                    tool_calls=_tool_calls_from_acc(tool_acc),
                    usage={},
                    latency_ms=int((time.perf_counter() - started) * 1000),
                )
                latency_total += result.latency_ms
            else:
                result = client.chat(messages, tools=tool_defs(), tool_choice="auto", json_mode=False)
                _acc_usage(usage_total, result.usage)
                latency_total += result.latency_ms

            if result.tool_calls:
                messages.append({"role": "assistant", "content": result.content or "",
                                 "tool_calls": result.tool_calls})
                for call in result.tool_calls:
                    if tool_calls_made >= _MAX_TOOL_CALLS:
                        break
                    function = (call.get("function") or {})
                    name = function.get("name") or "unknown"
                    call_id = call.get("id") or f"call_{tool_calls_made + 1}"
                    try:
                        args = _parse_args(function.get("arguments"))
                        tool_result = execute_tool(conn, vid, name, args)
                    except (ValueError, json.JSONDecodeError) as exc:
                        tool_result = execute_tool(conn, vid, name, None)
                        tool_result.ok = False
                        tool_result.error = f"参数解析失败：{exc}"
                        tool_result.summary = tool_result.error
                        args = {}
                    mapping = _absorb_facts(facts, tool_result, name)
                    payload = _tool_payload(tool_result, mapping)
                    tool_calls_made += 1
                    item = {"name": name, "args": args, "ok": tool_result.ok,
                            "summary": tool_result.summary, "fact_count": len(payload["facts"]),
                            "error": tool_result.error or ""}
                    used.append(item)
                    if stream:
                        yield {"type": "tool", **item}
                    for note in tool_result.notes:
                        if note and note not in notes:
                            notes.append(note)
                    _merge_suggested(suggested, tool_result.suggested)
                    messages.append({"role": "tool", "tool_call_id": call_id,
                                     "content": json.dumps(payload, ensure_ascii=False,
                                                           separators=(",", ":"), default=str)})
                if tool_calls_made >= _MAX_TOOL_CALLS:
                    break
                continue

            # 没有工具调用：可能是最终 JSON，也可能是普通文本；先尝试解析。
            if result.content:
                try:
                    parsed = (_parse_final_content(result.content) if stream
                              else _parse_json_content(result.content))
                    break
                except (ValueError, json.JSONDecodeError):
                    pending_content = result.content
                    break

        if parsed is None:
            if pending_content:
                messages.append({"role": "assistant", "content": pending_content})
            messages.append({
                "role": "user",
                "content": ("请基于以上工具结果，严格按规定 JSON 结构输出最终回答；"
                            "answer 必须放在 JSON 的第一个字段；不要调用工具，不要补造事实。"),
            })
            if stream:
                yield {"type": "status", "text": "正在基于工具事实生成回答…"}
                started = time.perf_counter()
                reader = AnswerDeltaReader()
                chunks: list[str] = []
                last_usage: dict = {}
                for chunk in client.chat_stream(messages, json_mode=True, max_tokens=s.max_tokens):
                    if chunk.get("usage"):
                        last_usage = chunk["usage"]
                    raw = chunk.get("content") or ""
                    if not raw:
                        continue
                    chunks.append(raw)
                    text = reader.feed(raw)
                    if text:
                        streamed_answer = True
                        yield {"type": "delta", "text": text}
                _acc_usage(usage_total, last_usage)
                latency_total += int((time.perf_counter() - started) * 1000)
                content = "".join(chunks)
                if not content.strip():
                    raise AIRequestError("AI 返回内容为空")
                parsed = _parse_final_content(content)
            else:
                final = client.chat(messages, tools=None, json_mode=True, max_tokens=s.max_tokens)
                _acc_usage(usage_total, final.usage)
                latency_total += final.latency_ms
                parsed = _parse_json_content(final.content)

        ctx["facts"] = facts
        ctx["notes"] = notes
        ctx["suggested"] = suggested
        resp = _success(ctx, parsed, usage_total, latency_total, generation_id)
        resp["mode"] = "chat"
        resp["answer"] = resp["sections"]["conclusion"]
        resp["tools_used"] = used
        resp["context"] = context
        if stream and not streamed_answer:
            yield {"type": "delta", "text": resp["answer"]}
        _audit(conn, generation_id=generation_id, ctx=ctx,
               params={"messages": history, "context": context, "tools_used": used},
               context_hash=context_hash, status="ok", response=resp,
               usage=usage_total, latency_ms=latency_total)
        yield {"type": "result", "response": resp}
        return resp
    except (AIRequestError, ValueError, json.JSONDecodeError) as exc:
        reason = f"AI 研究助手生成失败：{exc}"
        log.warning("AI chat fallback: %s", exc)
        ctx["facts"] = facts
        ctx["notes"] = notes
        ctx["fallback_bullets"] = [{"text": "可继续使用各页面的确定性指标、场景 AI 解读或数据中心完成研究。",
                                    "basis": []}]
        resp = _fallback(ctx, reason)
        resp["tools_used"] = used
        _audit(conn, generation_id=generation_id, ctx=ctx,
               params={"messages": history, "context": context, "tools_used": used},
               context_hash=context_hash, status="fallback", response=resp, error=str(exc))
        yield {"type": "result", "response": resp}
        return resp
    except Exception as exc:  # noqa: BLE001 - 任何异常都必须降级
        reason = "AI 研究助手暂时不可用，请稍后重试。"
        log.exception("AI chat unexpected error: %s", exc)
        ctx["facts"] = facts
        ctx["notes"] = notes
        ctx["fallback_bullets"] = [{"text": "可继续使用各页面的确定性指标、场景 AI 解读或数据中心完成研究。",
                                    "basis": []}]
        resp = _fallback(ctx, reason)
        resp["tools_used"] = used
        _audit(conn, generation_id=generation_id, ctx=ctx,
               params={"messages": history, "context": context, "tools_used": used},
               context_hash=context_hash, status="fallback", response=resp, error=str(exc))
        yield {"type": "result", "response": resp}
        return resp


def chat(conn: sqlite3.Connection, vid: str, params: dict) -> dict:
    """非流式研究问答；AI 失败时返回可读降级信息，不影响其它看板。"""
    for event in _chat_run(conn, vid, params, stream=False):
        if event.get("type") == "result":
            return event["response"]
    raise RuntimeError("研究问答未返回结果")


def chat_stream(conn: sqlite3.Connection, vid: str, params: dict):
    """SSE 流式研究问答；事件：status / tool / delta / done。"""
    for event in _chat_run(conn, vid, params, stream=True):
        if event.get("type") == "result":
            yield sse("done", event["response"])
        else:
            yield sse(event["type"], event)
