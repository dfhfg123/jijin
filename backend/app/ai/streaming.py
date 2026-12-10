"""流式回答相关工具：SSE 编码、增量读取 JSON answer、纯文本分段解析。"""
from __future__ import annotations

import json
import re


def sse(event: str, data) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str)
    return f"event: {event}\ndata: {payload}\n\n"


class AnswerDeltaReader:
    """从流式 JSON 里只提取 answer 字段，供前端边生成边显示。

    模型输出被要求 answer 在前；若模型没有按 JSON 返回，则退化为透传纯文本。
    """

    def __init__(self) -> None:
        self.buf = ""
        self.pos = 0
        self.started = False
        self.finished = False
        self.plain = False
        self._sent_plain = 0
        self._mode = "normal"  # normal | escape | unicode
        self._unicode = ""
        self._high_surrogate: int | None = None

    def _feed_char(self, ch: str) -> str:
        if self._mode == "unicode":
            self._unicode += ch
            if len(self._unicode) < 4:
                return ""
            raw, self._unicode = self._unicode, ""
            self._mode = "normal"
            try:
                code = int(raw, 16)
            except ValueError:
                return ""
            if 0xD800 <= code <= 0xDBFF:
                self._high_surrogate = code
                return ""
            if 0xDC00 <= code <= 0xDFFF:
                high = self._high_surrogate or 0xD800
                self._high_surrogate = None
                return chr(0x10000 + ((high - 0xD800) << 10) + (code - 0xDC00))
            self._high_surrogate = None
            return chr(code)
        if self._mode == "escape":
            self._mode = "normal"
            if ch == "u":
                self._mode = "unicode"
                self._unicode = ""
                return ""
            return {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f",
                    '"': '"', "\\": "\\", "/": "/"}.get(ch, ch)
        if ch == "\\":
            self._mode = "escape"
            return ""
        if ch == '"':
            self.finished = True
            return ""
        return ch

    def feed(self, chunk: str) -> str:
        if self.finished or not chunk:
            return ""
        self.buf += chunk
        if not self.started:
            head = self.buf.lstrip()
            if head and not head.startswith("{"):
                self.plain = True
                self.started = True
                self._sent_plain = len(self.buf)
                return self.buf
            match = re.search(r'"answer"\s*:\s*"', self.buf)
            if not match:
                return ""
            self.pos = match.end()
            self.started = True
        if self.plain:
            text = self.buf[self._sent_plain:]
            self._sent_plain = len(self.buf)
            return text
        out: list[str] = []
        while self.pos < len(self.buf) and not self.finished:
            ch = self.buf[self.pos]
            self.pos += 1
            piece = self._feed_char(ch)
            if piece:
                out.append(piece)
        return "".join(out)


def parse_text_sections(text: str) -> dict:
    """解析模型可能返回的纯文本分段格式，作为 JSON 失败的兜底。"""
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    aliases = {
        "结论": "conclusion", "回答": "conclusion", "答案": "conclusion",
        "事实依据": "evidence", "依据": "evidence", "事实": "evidence",
        "口径与限制": "caveats", "口径": "caveats", "限制": "caveats",
        "下一步查看": "next_steps", "下一步": "next_steps", "建议": "next_steps",
        "引用": "citations", "citation_ids": "citations",
    }
    sections: dict[str, list[str]] = {"conclusion": [], "evidence": [], "caveats": [],
                                      "next_steps": [], "citations": []}
    current = "conclusion"
    found_heading = False
    for line in cleaned.splitlines():
        raw = line.strip()
        if not raw:
            continue
        key = raw.strip("#*【】 ").rstrip("：:")
        key = key.strip()
        if key in aliases:
            current = aliases[key]
            found_heading = True
            continue
        if raw.startswith("-") or raw.startswith("·") or re.match(r"^\d+[.、]", raw):
            raw = re.sub(r"^[-·]\s*", "", raw)
            raw = re.sub(r"^\d+[.、]\s*", "", raw)
        sections[current].append(raw)
    if not found_heading:
        sections["conclusion"] = [cleaned]
    conclusion = "\n".join(sections["conclusion"]).strip()
    evidence = [x for x in sections["evidence"] if x]
    caveats = [x for x in sections["caveats"] if x]
    next_steps = [x for x in sections["next_steps"] if x]
    citations = re.findall(r"\[(F\d+)\]", cleaned)
    for item in sections["citations"]:
        citations.extend(re.findall(r"F\d+", item))
    return {
        "conclusion": conclusion,
        "evidence": evidence,
        "caveats": caveats,
        "next_steps": next_steps,
        "citation_ids": list(dict.fromkeys(citations)),
    }
