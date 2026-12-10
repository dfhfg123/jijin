"""AI 配置：只从后端环境变量读取，密钥不进入前端或仓库。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.config import ROOT


def _load_dotenv(path: Path) -> None:
    """轻量 .env 读取，避免为一个小功能新增依赖；已存在的环境变量优先。"""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(ROOT / ".env")


def _bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on", "y")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class AISettings:
    enabled: bool
    base_url: str
    api_key: str
    model: str
    timeout: int
    max_tokens: int
    temperature: float
    cache_ttl_seconds: int
    max_tool_rounds: int
    prompt_version: str

    @property
    def configured(self) -> bool:
        return bool(self.enabled and self.api_key and self.base_url and self.model)


@lru_cache(maxsize=1)
def get_settings() -> AISettings:
    return AISettings(
        enabled=_bool("AI_ENABLED", False),
        base_url=os.environ.get("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1").rstrip("/"),
        api_key=os.environ.get("SILICONFLOW_API_KEY", "").strip(),
        model=os.environ.get("AI_MODEL", "deepseek-ai/DeepSeek-V4.1-Flash").strip(),
        timeout=_int("AI_TIMEOUT", 60),
        max_tokens=_int("AI_MAX_TOKENS", 1200),
        temperature=_float("AI_TEMPERATURE", 0.2),
        cache_ttl_seconds=_int("AI_CACHE_TTL_SECONDS", 600),
        max_tool_rounds=_int("AI_MAX_TOOL_ROUNDS", 3),
        prompt_version=os.environ.get("AI_PROMPT_VERSION", "ai-research-v1.5").strip(),
    )


def status() -> dict:
    s = get_settings()
    return dict(
        enabled=s.enabled,
        configured=s.configured,
        available=s.configured,
        base_url=s.base_url,
        model=s.model,
        prompt_version=s.prompt_version,
        timeout=s.timeout,
        max_tokens=s.max_tokens,
        temperature=s.temperature,
        cache_ttl_seconds=s.cache_ttl_seconds,
        api_key_configured=bool(s.api_key),
        disclaimer="AI 生成内容基于系统已计算指标，不构成投资建议。",
    )
