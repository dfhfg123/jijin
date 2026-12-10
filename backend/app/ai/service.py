"""AI 解读编排：构造事实、调用模型、校验引用、缓存与审计。"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import uuid
from datetime import datetime, timedelta

from app.ai.client import AIRequestError, SiliconFlowClient
from app.ai.config import get_settings
from app.ai.context import ContextError, build_context
from app.ai.prompts import build_interpret_messages

log = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _cutoff(ttl: int) -> str:
    return (datetime.now() - timedelta(seconds=max(0, ttl))).strftime("%Y-%m-%d %H:%M:%S")


def _context_hash(ctx: dict, params: dict, vid: str) -> str:
    s = get_settings()
    key = {
        "scene": ctx.get("scene"),
        "params": params,
        "version_id": vid,
        "prompt_version": s.prompt_version,
        "model": s.model,
    }
    raw = json.dumps(key, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _parse_json_content(content: str) -> dict:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("模型未返回 JSON 对象")
        data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("模型返回的 JSON 不是对象")
    return data


def _as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        out = []
        for x in value:
            if isinstance(x, str) and x.strip():
                out.append(x.strip())
            elif isinstance(x, dict):
                text = x.get("text") or x.get("content") or x.get("message")
                if text:
                    out.append(str(text).strip())
        return out
    return [str(value)]


def _all_text(data: dict) -> str:
    parts = [str(data.get("conclusion") or "")]
    for key in ("evidence", "caveats", "next_steps"):
        parts.extend(_as_list(data.get(key)))
    return "\n".join(parts)


def _normalize_sections(data: dict) -> dict:
    conclusion = str(data.get("conclusion") or data.get("answer") or data.get("summary") or "").strip()
    evidence = _as_list(data.get("evidence"))
    caveats = _as_list(data.get("caveats"))
    next_steps = _as_list(data.get("next_steps"))
    if not conclusion and evidence:
        conclusion = evidence[0]
        evidence = evidence[1:]
    if not conclusion:
        raise ValueError("模型未返回结论")
    citation_ids = data.get("citation_ids")
    if isinstance(citation_ids, str):
        citation_ids = [x.strip() for x in citation_ids.split(",") if x.strip()]
    if not isinstance(citation_ids, list):
        citation_ids = []
    citation_ids = [str(x).strip() for x in citation_ids if str(x).strip()]
    if not citation_ids:
        citation_ids = re.findall(r"\[(F\d+)\]", _all_text(data))
    # 去重保序
    citation_ids = list(dict.fromkeys(citation_ids))
    return dict(conclusion=conclusion, evidence=evidence, caveats=caveats,
                next_steps=next_steps, citation_ids=citation_ids)


def _number_variants(value) -> set[str]:
    if value is None:
        return set()
    if not isinstance(value, (int, float)):
        return {str(value)}
    v = float(value)
    variants = {
        str(value), f"{v:.0f}", f"{v:.1f}", f"{v:.2f}", f"{v:.3f}",
        f"{abs(v):.0f}", f"{abs(v):.1f}", f"{abs(v):.2f}", f"{abs(v):.3f}",
    }
    try:
        variants.add(f"{v:,.0f}")
        variants.add(f"{v:,.2f}")
        variants.add(f"{abs(v):,.0f}")
        variants.add(f"{abs(v):,.2f}")
    except (ValueError, TypeError):
        pass
    return {x for x in variants if x}


def _validate_output(data: dict, facts: list[dict]) -> dict:
    by_id = {f["fact_id"]: f for f in facts}
    cited = data.get("citation_ids") or []
    invalid = [x for x in cited if x not in by_id]
    valid = [x for x in cited if x in by_id]
    text = _all_text(data).replace(",", "")
    without_number = []
    for fid in valid:
        fact = by_id[fid]
        variants = _number_variants(fact.get("value"))
        for key, value in fact.items():
            if key in ("value", "fact_id") or isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                variants |= _number_variants(value)
        if variants and not any(v.replace(",", "") in text for v in variants):
            without_number.append(fid)
    sample_cited = [fid for fid in valid if by_id[fid].get("scope") == "sample"]
    missing_sample_label = bool(sample_cited) and "样本" not in text
    no_citations = bool(facts) and not cited
    if no_citations:
        note = "回答未提供事实引用，建议复核"
    elif invalid:
        note = "存在无效引用编号，建议复核"
    elif missing_sample_label:
        note = "引用了样本口径事实但未标注“样本”，建议复核"
    elif without_number:
        note = f"引用编号有效；{len(without_number)} 项事实仅作示例引用，未复述数字"
    else:
        note = "引用与数字校验通过"
    return dict(
        valid=not no_citations and not invalid and not missing_sample_label,
        cited_fact_ids=valid,
        invalid_citations=invalid,
        cited_without_number=without_number,
        missing_sample_label=missing_sample_label,
        no_citations=no_citations,
        note=note,
    )


def _fallback(ctx: dict, reason: str) -> dict:
    s = get_settings()
    bullets = ctx.get("fallback_bullets") or ctx.get("reference_bullets") or []
    return dict(
        available=False,
        reason=reason,
        scene=ctx.get("scene"),
        title=ctx.get("title"),
        stat_date=ctx.get("stat_date"),
        version_id=(ctx.get("version") or {}).get("version_id"),
        model=s.model,
        prompt_version=s.prompt_version,
        facts=ctx.get("facts") or [],
        fallback=dict(
            bullets=bullets,
            caliber=ctx.get("caliber") or "",
            disclaimer=ctx.get("disclaimer") or "",
        ),
        disclaimer=ctx.get("disclaimer") or "",
    )


def _success(ctx: dict, parsed: dict, usage: dict, latency_ms: int,
             generation_id: str) -> dict:
    s = get_settings()
    sections = _normalize_sections(parsed)
    facts = ctx.get("facts") or []
    by_id = {f["fact_id"]: f for f in facts}
    citations = [by_id[fid] for fid in sections["citation_ids"] if fid in by_id]
    validation = _validate_output(sections, facts)
    return dict(
        available=True,
        scene=ctx.get("scene"),
        title=ctx.get("title"),
        stat_date=ctx.get("stat_date"),
        scope=ctx.get("scope"),
        version_id=(ctx.get("version") or {}).get("version_id"),
        model=s.model,
        prompt_version=s.prompt_version,
        generation_id=generation_id,
        sections=dict(
            conclusion=sections["conclusion"],
            evidence=sections["evidence"],
            caveats=sections["caveats"],
            next_steps=sections["next_steps"],
        ),
        citations=citations,
        facts=facts,
        suggested=ctx.get("suggested") or [],
        notes=ctx.get("notes") or [],
        validation=validation,
        usage=usage,
        latency_ms=latency_ms,
        cached=False,
        disclaimer=ctx.get("disclaimer") or "",
    )


def _cache_get(conn: sqlite3.Connection, context_hash: str) -> dict | None:
    s = get_settings()
    row = conn.execute(
        "SELECT response_text FROM ai_generation WHERE context_hash=? AND status='ok' "
        "AND created_at>=? ORDER BY created_at DESC LIMIT 1",
        (context_hash, _cutoff(s.cache_ttl_seconds))).fetchone()
    if not row:
        return None
    try:
        data = json.loads(row["response_text"] or "{}")
    except json.JSONDecodeError:
        return None
    if not data.get("available"):
        return None
    data["cached"] = True
    return data


def _audit(conn: sqlite3.Connection, *, generation_id: str, ctx: dict, params: dict,
           context_hash: str, status: str, response: dict, usage: dict | None = None,
           latency_ms: int | None = None, error: str = "") -> None:
    s = get_settings()
    with conn:
        conn.execute(
            "INSERT INTO ai_generation(generation_id,scene,version_id,stat_date,model,prompt_version,"
            "context_hash,request_json,response_text,citations_json,usage_json,latency_ms,status,error,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (generation_id, ctx.get("scene") or params.get("scene") or "", ctx.get("version", {}).get("version_id"),
             ctx.get("stat_date"), s.model, s.prompt_version, context_hash,
             json.dumps({"params": params, "facts": ctx.get("facts") or []}, ensure_ascii=False,
                        separators=(",", ":"), default=str),
             json.dumps(response, ensure_ascii=False, separators=(",", ":"), default=str),
             json.dumps([c.get("fact_id") for c in response.get("citations") or []], ensure_ascii=False),
             json.dumps(usage or {}, ensure_ascii=False), latency_ms, status, error or None, _now()))


def interpret(conn: sqlite3.Connection, vid: str, params: dict) -> dict:
    """返回 AI 解读；任何 AI 失败都降级为确定性结论，不阻塞页面。"""
    s = get_settings()
    try:
        ctx = build_context(conn, vid, params)
    except ContextError:
        raise
    context_hash = _context_hash(ctx, params, vid)

    cached = _cache_get(conn, context_hash)
    if cached:
        return cached

    if not s.configured:
        reason = "AI 未配置或未启用；已回退到确定性结论。"
        resp = _fallback(ctx, reason)
        _audit(conn, generation_id=f"G{uuid.uuid4().hex[:12]}", ctx=ctx, params=params,
               context_hash=context_hash, status="fallback", response=resp, error=reason)
        return resp

    generation_id = f"G{uuid.uuid4().hex[:12]}"
    try:
        result = SiliconFlowClient(s).chat(build_interpret_messages(ctx))
        parsed = _parse_json_content(result.content)
        resp = _success(ctx, parsed, result.usage, result.latency_ms, generation_id)
        _audit(conn, generation_id=generation_id, ctx=ctx, params=params,
               context_hash=context_hash, status="ok", response=resp,
               usage=result.usage, latency_ms=result.latency_ms)
        return resp
    except (AIRequestError, ValueError, json.JSONDecodeError) as exc:
        reason = f"AI 生成失败，已回退到确定性结论：{exc}"
        log.warning("AI interpret fallback: %s", exc)
        resp = _fallback(ctx, reason)
        _audit(conn, generation_id=generation_id, ctx=ctx, params=params,
               context_hash=context_hash, status="fallback", response=resp, error=str(exc))
        return resp
    except Exception as exc:  # noqa: BLE001 - 任何异常都必须降级
        reason = "AI 生成异常，已回退到确定性结论。"
        log.exception("AI interpret unexpected error: %s", exc)
        resp = _fallback(ctx, reason)
        _audit(conn, generation_id=generation_id, ctx=ctx, params=params,
               context_hash=context_hash, status="fallback", response=resp, error=str(exc))
        return resp
