"""SiliconFlow / OpenAI 兼容聊天客户端。"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

import requests

from app.ai.config import AISettings, get_settings


class AIRequestError(RuntimeError):
    """AI 请求失败；上层据此降级到确定性结论。"""


@dataclass
class ChatResult:
    content: str
    usage: dict
    model: str
    latency_ms: int
    raw: dict
    tool_calls: list[dict] = field(default_factory=list)
    finish_reason: str = ""
    assistant_message: dict = field(default_factory=dict)


class SiliconFlowClient:
    def __init__(self, settings: AISettings | None = None):
        self.settings = settings or get_settings()
        self.session = requests.Session()

    def _post(self, payload: dict) -> dict:
        url = f"{self.settings.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.api_key}",
            "Content-Type": "application/json",
        }
        last_error = ""
        for attempt in range(2):
            try:
                resp = self.session.post(url, json=payload, headers=headers,
                                         timeout=self.settings.timeout)
                if resp.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                    last_error = f"HTTP {resp.status_code}"
                    time.sleep(0.8)
                    continue
                if resp.status_code >= 400:
                    detail = ""
                    try:
                        body = resp.json()
                        detail = body.get("error", {}).get("message") or body.get("message") or ""
                    except ValueError:
                        detail = resp.text[:300]
                    raise AIRequestError(f"AI 服务返回 HTTP {resp.status_code}: {detail or last_error}")
                try:
                    return resp.json()
                except ValueError as exc:
                    raise AIRequestError("AI 服务返回了非 JSON 响应") from exc
            except requests.Timeout as exc:
                last_error = "请求超时"
                if attempt == 0:
                    continue
                raise AIRequestError(f"AI 请求超时（{self.settings.timeout}s）") from exc
            except requests.RequestException as exc:
                last_error = str(exc)
                if attempt == 0:
                    continue
                raise AIRequestError(f"AI 请求失败：{last_error}") from exc
        raise AIRequestError(f"AI 请求失败：{last_error}")

    def chat_stream(self, messages: list[dict[str, Any]], *, max_tokens: int | None = None,
                    temperature: float | None = None, json_mode: bool = True,
                    tools: list[dict[str, Any]] | None = None,
                    tool_choice: str | None = None):
        """流式聊天；逐块 yield {content, model, usage, finish_reason}。

        流式请求不做自动重试，避免已输出的 token 被重复。
        """
        if not self.settings.configured:
            raise AIRequestError("AI 未配置：请设置 AI_ENABLED=1 与 SILICONFLOW_API_KEY")
        payload: dict[str, Any] = {
            "model": self.settings.model,
            "messages": messages,
            "temperature": self.settings.temperature if temperature is None else temperature,
            "max_tokens": self.settings.max_tokens if max_tokens is None else max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice or "auto"
        url = f"{self.settings.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        try:
            resp = self.session.post(url, json=payload, headers=headers, stream=True,
                                     timeout=(10, self.settings.timeout))
        except requests.Timeout as exc:
            raise AIRequestError(f"AI 流式请求超时（{self.settings.timeout}s）") from exc
        except requests.RequestException as exc:
            raise AIRequestError(f"AI 流式请求失败：{exc}") from exc

        with resp:
            if resp.status_code >= 400:
                detail = ""
                try:
                    body = resp.json()
                    detail = body.get("error", {}).get("message") or body.get("message") or ""
                except ValueError:
                    detail = resp.text[:300]
                raise AIRequestError(f"AI 服务返回 HTTP {resp.status_code}: {detail}")
            resp.encoding = "utf-8"
            got_content = False
            got_tool = False
            try:
                for line in resp.iter_lines(decode_unicode=True):
                    if not line:
                        continue
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data or data == "[DONE]":
                        if data == "[DONE]":
                            break
                        continue
                    try:
                        obj = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    choices = obj.get("choices") or []
                    text = ""
                    finish = ""
                    if choices:
                        choice = choices[0] or {}
                        delta = choice.get("delta") or {}
                        text = delta.get("content") or ""
                        tool_deltas = delta.get("tool_calls") or []
                        finish = choice.get("finish_reason") or ""
                        if text:
                            got_content = True
                        if tool_deltas:
                            got_tool = True
                    else:
                        tool_deltas = []
                    yield {
                        "content": text,
                        "tool_calls": tool_deltas,
                        "model": obj.get("model") or self.settings.model,
                        "usage": obj.get("usage") or {},
                        "finish_reason": finish,
                    }
            except requests.RequestException as exc:
                raise AIRequestError(f"AI 流式响应中断：{exc}") from exc
            if not got_content and not got_tool:
                raise AIRequestError("AI 流式返回内容为空")

    def chat(self, messages: list[dict[str, Any]], *, max_tokens: int | None = None,
             temperature: float | None = None, json_mode: bool = True,
             tools: list[dict[str, Any]] | None = None,
             tool_choice: str | None = None) -> ChatResult:
        if not self.settings.configured:
            raise AIRequestError("AI 未配置：请设置 AI_ENABLED=1 与 SILICONFLOW_API_KEY")
        payload: dict[str, Any] = {
            "model": self.settings.model,
            "messages": messages,
            "temperature": self.settings.temperature if temperature is None else temperature,
            "max_tokens": self.settings.max_tokens if max_tokens is None else max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice or "auto"
        started = time.perf_counter()
        body = self._post(payload)
        latency_ms = int((time.perf_counter() - started) * 1000)
        choices = body.get("choices") or []
        if not choices:
            raise AIRequestError("AI 服务未返回 choices")
        choice = choices[0]
        message = choice.get("message") or {}
        content = message.get("content") or ""
        tool_calls = message.get("tool_calls") or []
        if not content.strip() and not tool_calls:
            raise AIRequestError("AI 返回内容为空")
        return ChatResult(
            content=content.strip(),
            usage=body.get("usage") or {},
            model=body.get("model") or self.settings.model,
            latency_ms=latency_ms,
            raw=body,
            tool_calls=tool_calls,
            finish_reason=choice.get("finish_reason") or "",
            assistant_message=message,
        )
