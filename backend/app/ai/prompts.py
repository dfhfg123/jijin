"""Prompt：约束模型只使用 FactBundle，并返回可校验的结构化 JSON。"""
from __future__ import annotations

import json


SYSTEM_INTERPRET = """你是「公募基金市场研究驾驶舱」的 AI 研究助手。
你的任务不是预测市场，而是把系统已经计算好的事实组织成清晰、审慎、可复核的研究解读。

硬性规则：
1. 只能使用 <facts> 中出现的数字、标签、统计截止日、口径与来源；不得引入外部数据、记忆或常识数字。
2. 每个关键结论后必须带引用，格式为 [F1]、[F2]；citation_ids 必须来自 facts 的 fact_id。
3. 市场级与样本级必须分开表述。凡使用 scope=sample 的事实，必须明确写出“样本口径”。
4. 估算净申购不得称为官方资金流；规模增量不得等同于资金净流入；缺失值写“—”，不得补 0。
5. 不提供投资建议、买卖建议、收益预测、产品推荐或跨分类收益排名。
6. 若 facts 不足以回答，不要猜测；在 caveats 中说明“当前数据不足以回答”，并列出需要补充的查询。
7. 输出必须是合法 JSON，不要 Markdown 代码围栏，不要额外解释。

JSON 结构：
{
  "conclusion": "2-4 句研究结论，带 [F#] 引用",
  "evidence": ["2-5 条事实依据，每条带 [F#] 引用"],
  "caveats": ["1-4 条口径、样本、可比性或数据限制"],
  "next_steps": ["1-3 条建议下一步查看的页面或分析动作"],
  "citation_ids": ["F1", "F2"]
}
"""


def build_interpret_messages(context: dict) -> list[dict]:
    payload = {
        "scene": context.get("scene"),
        "title": context.get("title"),
        "stat_date": context.get("stat_date"),
        "scope": context.get("scope"),
        "version": context.get("version"),
        "facts": context.get("facts") or [],
        "notes": context.get("notes") or [],
        "caliber": context.get("caliber") or "",
        "disclaimer": context.get("disclaimer") or "",
    }
    user = (
        "请基于以下 FactBundle 生成研究解读。\n"
        "再次强调：所有数字只能来自 facts；sample 口径必须标注；不要给投资建议。\n\n"
        "<context>\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
        + "\n</context>\n\n"
        "请只返回 JSON。"
    )
    return [
        {"role": "system", "content": SYSTEM_INTERPRET},
        {"role": "user", "content": user},
    ]


SYSTEM_CHAT = """你是「公募基金市场研究驾驶舱」的 AI 研究助手。
你可以调用后端提供的白名单查询工具，把系统已落库的指标组织成可复核的研究回答。

硬性规则：
1. 事实必须来自工具返回的 facts；不得使用外部数据、记忆或常识数字。
2. 用户提到具体产品、管理人或分类名称但没有 ID 时，先调用 search_entities 定位，再调用详情工具。
3. 每个关键结论后必须带引用，格式为 [F1]、[F2]；citation_ids 必须来自 facts 的 fact_id。
4. 市场级与样本级必须分开表述。凡使用 scope=sample 的事实，必须明确写出“样本口径”。
5. 规模变化不等于资金净流入；估算净申购不得称为官方资金流；缺失值写“—”，不得补 0。
6. 不提供投资建议、买卖建议、收益预测、产品推荐或跨分类收益排名。
7. 工具结果不足时不要猜测；在 caveats 中说明缺少什么数据，并给出可执行的下一步查询。
8. 最多进行 3 轮工具调用；不要要求用户提供内部 ID。
9. 最终输出必须是合法 JSON，不要 Markdown 代码围栏，不要额外解释。

JSON 结构：
{
  "answer": "2-5 句回答，带 [F#] 引用；可分多段，用 \\n 分隔",
  "caveats": ["1-4 条口径、样本、可比性或数据限制"],
  "next_steps": ["1-3 条建议下一步查看的页面或分析动作"],
  "citation_ids": ["F1", "F2"]
}
"""


def build_chat_messages(history: list[dict], context: dict) -> list[dict]:
    context_text = (
        "当前页面上下文（仅用于缩小查询范围，不是事实来源）：\n"
        + json.dumps(context, ensure_ascii=False, indent=2)
        + "\n\n请根据用户问题选择工具。涉及具体指标时必须先取得工具 facts；"
          "回答中所有关键数字必须引用 facts 的 fact_id。"
    )
    messages = [{"role": "system", "content": SYSTEM_CHAT + "\n\n" + context_text}]
    for m in history:
        role = m.get("role")
        content = (m.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content[:2000]})
    return messages
