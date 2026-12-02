"""带限流与重试的 HTTP 客户端。

东方财富对高频请求会返回 429/514（Frequency Capped）。所有采集统一走这里：
- 同一 host 全局最小间隔（默认 0.28s ≈ 3.5 req/s）
- 429/514 指数退避，最多 4 次
- 每个线程独立 Session，避免连接池竞争
"""
from __future__ import annotations

import random
import threading
import time
from typing import Any

import requests

UA = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Accept": "*/*",
}
EM_HEADERS = {**UA, "Referer": "https://fund.eastmoney.com/"}


class RateLimiter:
    def __init__(self, min_interval: float = 0.28) -> None:
        self.min_interval = min_interval
        self._lock = threading.Lock()
        self._last = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = self.min_interval - (now - self._last)
            if delay > 0:
                time.sleep(delay)
                now = time.monotonic()
            self._last = now


class Fetcher:
    def __init__(self, min_interval: float = 0.28, timeout: int = 25) -> None:
        self.limiter = RateLimiter(min_interval)
        self.timeout = timeout
        self._local = threading.local()

    def _session(self) -> requests.Session:
        s = getattr(self._local, "session", None)
        if s is None:
            s = requests.Session()
            s.headers.update(UA)
            self._local.session = s
        return s

    def get(self, url: str, *, params: dict | None = None, headers: dict | None = None,
            timeout: int | None = None, allow_status: tuple[int, ...] = ()) -> requests.Response:
        last_exc: Exception | None = None
        for attempt in range(5):
            self.limiter.wait()
            try:
                r = self._session().get(url, params=params, headers=headers or UA,
                                        timeout=timeout or self.timeout)
                if r.status_code in (429, 514, 503):
                    if r.status_code in allow_status:
                        return r
                    wait = min(30.0, (2 ** attempt) + random.random())
                    time.sleep(wait)
                    last_exc = RuntimeError(f"HTTP {r.status_code} {url}")
                    continue
                r.raise_for_status()
                return r
            except requests.RequestException as exc:
                last_exc = exc
                if attempt >= 4:
                    break
                time.sleep(min(12.0, (2 ** attempt) + random.random()))
        assert last_exc is not None
        raise last_exc

    def get_json(self, url: str, **kwargs: Any) -> Any:
        r = self.get(url, **kwargs)
        return r.json()
