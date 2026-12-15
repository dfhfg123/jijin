# AI 接入方案：可信研究层（Grounded Research Layer）

> 目标：让 AI 提升研究效率与表达质量，但不改变本项目的核心资产——**数字可复算、口径可追溯、结论可复核**。
> 本文只讨论设计与落地顺序，不包含任何密钥；密钥只能放后端环境变量。

---

## 0. 已实现（Phase 0 / Phase 1 / Phase 2）

### Phase 0 / Phase 1：场景化研究解读
- `backend/app/ai/config.py`：后端环境变量配置、脱敏状态、`.env` 轻量加载。
- `backend/app/ai/client.py`：SiliconFlow 客户端，支持 JSON mode、工具调用、超时、429/5xx 单次重试。
- `backend/app/ai/context.py`：把 `query.py` 指标整理为带 `fact_id` 的 FactBundle，覆盖市场、分类、管理人、产品、同业对比、新发场景。
- `backend/app/ai/prompts.py`：固定输出结构（结论/依据/口径限制/下一步）与引用规则。
- `backend/app/ai/service.py`：编排、缓存、引用与数字校验、审计、失败降级。
- `POST /api/ai/interpret`、`GET /api/ai/status`；`ai_generation` / `ai_feedback` 审计表。
- 前端 `AIInsight` 组件已接入市场总览、研究摘要、产品详情、同业对比；支持事实引用、口径提示、保存为研究记录。研究报告页的 AI 摘要进入页面自动生成，筛选条件变化时自动重算，也可手动重新生成。

### Phase 2：AI 研究问答
- `backend/app/ai/tools.py`：白名单工具注册与执行。
  - `search_entities`：按名称定位产品 / 管理人 / 分类 ID。
  - `market_overview`、`category_analysis`、`manager_ranking`、`manager_detail`、`fund_detail`、`compare_funds`、`fund_list`、`issue_analysis`、`data_quality`。
- `backend/app/ai/chat.py`：最多 3 轮工具调用、全局事实重新编号（多工具 `[F#]` 不冲突）、引用/数字/样本口径校验、审计、失败降级。
- `POST /api/ai/chat`：非流式问答；`{ messages: [...], context?: {...} }`；最多 8 条历史消息，单条 2000 字。
- `POST /api/ai/chat/stream`：SSE 流式问答。
  - `status`：正在理解问题 / 检索事实 / 生成回答
  - `tool`：工具名、参数、是否成功、返回事实数
  - `delta`：增量回答文本
  - `done`：完整结构化结果（事实、引用、校验、工具、token、耗时、generation_id）
  - `error`：流内异常
- `backend/app/ai/streaming.py`：从流式 JSON 中增量提取 `answer` 字段；模型不按 JSON 返回时退化为纯文本透传与分段解析。
- 前端 `ResearchAssistant`：全局右下角抽屉，自动携带当前页面上下文（统计期、分类、管理人、产品、对比选择），支持建议问题、流式回答、工具状态、事实卡片、下钻、保存为研究记录。
- 工具结果有硬上限：最多 8 次工具调用、最多 120 条事实进入上下文；所有查询只读且按 `version_id` 隔离。
- 回答未提供引用、引用失效或样本事实未标注“样本口径”时，校验状态会标记为“需复核”。

流式不降低校验强度：`delta` 只负责显示，`done` 仍经过引用有效性、数字复述、样本口径三层校验后才落审计。

当前 prompt version：`ai-research-v1.5`。

已知限制：
- 样例数据 `fact_issue_market` 为空时，`issue_analysis` 工具会返回“当前数据暂无全市场新发数据”，问答会据此说明缺口。
- 管理人对比尚未注册为问答工具；产品同业对比已支持。

---

## 1. 现状判断

当前系统已经具备接入 AI 的良好前提：

| 现有能力 | 对 AI 的价值 |
| --- | --- |
| `pipeline/metrics.py` 统一计算指标 | AI 不需要也不应该重新算数 |
| `services/query.py` 只读查询、按 `version_id` 隔离 | 可作为 AI 的白名单工具层 |
| `services/insight.py` 已生成带 `basis` 的确定性结论 | 可直接作为 AI 的事实底稿 |
| `dataset_version` + 质量/对账/freshness | AI 回答可携带版本、口径、样本标记 |
| `research_note` 研究记录 | AI 结果可留存、可复核 |
| 导出中心 CSV/XLSX | AI 报告可复用同一批快照数据 |

因此，AI 的定位不是“再做一个聊天机器人”，而是：

> **在已计算事实之上的理解、编排与表达层。**

---

## 2. 设计原则

1. **数字由系统算，AI 只做理解与表达。**  
   AI 不直接查库、不写 SQL、不做二次指标计算。
2. **无事实不生成。**  
   每次调用先构造 `FactBundle`（带 `fact_id`、值、单位、统计日、口径、来源、下钻链接），AI 只能引用其中的数字。
3. **回答必须带引用。**  
   关键结论后跟 `[F1]` 这类引用，前端渲染为可点击的事实卡片。
4. **白名单工具，不做 Text-to-SQL。**  
   AI 只能选择 `market_overview`、`fund_list`、`compare_funds` 等已注册工具，并传结构化参数。
5. **口径随上下文走。**  
   样本/全市场、估算/官方、统计截止日、数据版本必须进入上下文，并在回答中保留。
6. **可降级。**  
   AI 超时或失败时，页面回退到现有确定性 `insight`，不阻塞核心看板。
7. **可审计。**  
   记录模型、prompt 版本、上下文 hash、引用、token 用量、耗时、状态。
8. **不构成投资建议。**  
   不输出买卖建议、收益预测、排名推荐；只做数据解释与研究线索。

---

## 3. 目标架构

```
前端
  AI 研究助手 / 场景解读 / 智能筛选 / 口径助手
        │
        ▼
FastAPI  /api/ai/*
  AiService（编排层）
    ├─ ContextBuilder ──► 现有 query.py / insight.py
    │                       └─ FactBundle（事实 + 引用 + 下钻）
    ├─ ToolRegistry（白名单查询工具）
    ├─ Guardrail（引用检查 / 数字校验 / 口径检查）
    └─ SiliconFlowClient（OpenAI 兼容接口）
        │
        ▼
SQLite  ai_generation / ai_message / ai_feedback
        （审计、缓存、反馈）
```

关键点：**LLM 在编排层，不在数据层。**  
所有数字先由后端算出，再进入 prompt。

---

## 4. 功能清单与优先级

| 优先级 | 功能 | 页面 | AI 做什么 | 事实来源 | 风险 |
| --- | --- | --- | --- | --- | --- |
| **P0** | 场景化 AI 解读 | 总览 / 专题 / 产品详情 / 对比 / 新发 / 数据中心 | 把当期确定性指标组织成研究摘要 | `insight` + 页面 payload | 低 |
| **P0** | AI 研究问答 | 新增“研究助手”页或抽屉 | 理解问题 → 调白名单工具 → 基于事实回答 | `query.py` 工具层 | 中 |
| **P1** | 自然语言智能筛选 | 产品研究 | 把自然语言转成受控筛选条件，确认后执行 | `fund_list` + 指标过滤 | 中 |
| **P1** | 同业对比/产品画像 | 产品详情 / 同业对比 | 解释差异、可比性、风险收益与费率位置 | `fund_detail` / `compare_funds` | 低 |
| **P1** | 口径与方法论助手 | 数据中心 / 报告页 | 基于 `docs/` 回答“为什么样本不能加总”等 | Markdown 文档检索 | 低 |
| **P2** | AI 研究报告草稿 | 研究报告 | 生成结构化报告草稿并保留引用与快照 | 冻结的 FactBundle | 中 |
| **P2** | 数据质量/更新解读 | 数据中心 | 解释 diff、质量问题、对账失败与处理建议 | `preview` / `quality` / `freshness` | 低 |
| **P3** | 字段映射建议 | 数据中心导入 | 建议 CSV 列到标准字段的映射、分类别名 | 上传文件头 + 数据字典 | 中高 |
| **P3** | 主题语义检索 | 产品研究 | 把“红利低波”“消费主题”等映射为检索词 | 基金名称/分类/管理人 | 低 |
| **P3** | 异动观察 | 总览 | 先规则检测异动，再让 AI 写观察 | 规则检测结果 | 中 |

### 建议的“第一版”

如果只做一件事：**AI 研究问答（P0）**，这是最能体现项目研究价值的功能。  
如果先要低风险见效：**场景化 AI 解读（P0）**，1～2 天可上线，且能立刻改善总览与报告页。

---

## 5. 推荐落地路线

### Phase 0：基础设施（0.5～1 天）

- `app/ai/config.py`：读取环境变量，缺省关闭 AI。
- `app/ai/client.py`：OpenAI 兼容客户端，超时、重试、用量记录。
- `app/ai/router.py`：`GET /api/ai/status`。
- `.env.example` + `.gitignore` 确认 `.env` 不入库。
- `requirements.txt` 增加 `httpx`。

环境变量建议：

```bash
AI_ENABLED=1
SILICONFLOW_BASE_URL=https://api.siliconflow.cn/v1
SILICONFLOW_API_KEY=请放在本机环境变量，不要提交
AI_MODEL=deepseek-ai/DeepSeek-V4.1-Flash
AI_TIMEOUT=60
AI_MAX_TOKENS=1200
AI_TEMPERATURE=0.2
```

### Phase 1：场景化 AI 解读（2～3 天）

- 新增 `POST /api/ai/interpret`，按 `scene` + 参数复用现有查询，构造 FactBundle。
- 前端在总览“研究速读”、报告页、产品详情、同业对比增加 **“AI 解读”** 按钮。
- 输出固定四段：**结论 / 依据 / 口径与限制 / 建议下一步查看**。
- 失败时保留原确定性结论，只显示轻量错误提示。
- 生成结果可“保存为研究记录”，同时保存引用与模型元数据。

### Phase 2：AI 研究问答（4～6 天）

- 新增 `POST /api/ai/chat`。
- 工具注册：市场总览、分类贡献、管理人排名、产品列表、产品详情、同业对比、发行分析、数据质量。
- 限制最多 3 轮工具调用；每次工具结果转成 FactBundle。
- 前端：建议问题、消息流、事实卡片、下钻链接、保存为研究记录。
- 加入数字校验：回答中的关键数字必须能在 FactBundle 中找到，否则标记“需复核”或重生成。

### Phase 3：智能筛选（2～3 天）

- 新增 `POST /api/ai/screen`，返回受控筛选对象，不直接返回结果。
- 前端展示解析后的条件 chips（规模、收益、回撤、分类、管理人、排序），用户确认后再调 `/api/funds`。
- 必须支持“我不确定”时的澄清，而不是猜一个条件。

### Phase 4：报告草稿与数据运维（3～5 天）

- `POST /api/ai/report`：从冻结 FactBundle 生成 Markdown/HTML 报告草稿，附引用与口径附录。
- 数据中心增加“AI 解读本次更新/质量问题”。
- 后续再考虑字段映射与主题检索。

---

## 6. API 设计草案

```http
GET  /api/ai/status
POST /api/ai/interpret   { scene, params }
POST /api/ai/chat        { messages: [...], context?: {...} }
POST /api/ai/screen      { query, universe?: {...} }
POST /api/ai/docs        { question }
POST /api/ai/report      { scene, params, format }
```

`scene` 建议枚举：

`market` / `category` / `manager` / `fund` / `compare_funds` / `compare_managers` / `issues` / `quality` / `report` / `docs`

---

## 7. FactBundle 约定

```json
{
  "fact_id": "F1",
  "metric": "total_aum",
  "label": "公募基金总规模",
  "value": 393204.86,
  "unit": "亿元",
  "stat_date": "2026-09-30",
  "version_id": "V001-...",
  "scope": "market",
  "caliber": "AMAC 官方统计口径 · 全市场",
  "source": "fact_market_total_monthly",
  "drill": "/funds?scope=sample"
}
```

回答中的引用格式：

```text
截至 2026-09-30，全市场公募基金规模为 393,204.86 亿元 [F1]，
较上月 +1.23% [F2]；其中增长主要由债券型基金贡献 [F3]。
```

前端把 `[F#]` 渲染成事实卡片，点击可下钻到对应页面。

---

## 8. Prompt 与护栏

系统 prompt 关键约束：

1. 只能使用 `<facts>` 中的数字、标签与口径；不得引入外部数据或记忆。
2. 每个关键结论后必须加 `[F#]` 引用。
3. 市场级与样本级必须分开表述；样本结论必须标注“样本口径”。
4. 估算净流入不得称为官方资金流；规模增量不得等同于资金净流入。
5. 缺失值写 `—`，不得补 0。
6. 不提供投资建议、买卖建议、收益预测。
7. facts 不足时回答“当前数据不足以回答”，并列出需要补充的查询。
8. 输出结构固定为：结论 / 依据 / 口径与限制 / 下一步查看。

建议再加两层程序化护栏：

- **数字校验**：抽取回答中的数字，与 FactBundle 值做容差匹配；未匹配的数字标记为“需复核”。
- **口径校验**：若回答提到样本数字但未出现“样本”字样，自动追加口径提示或拒绝。

---

## 9. 审计与缓存

建议新增表：

```sql
CREATE TABLE IF NOT EXISTS ai_generation (
    generation_id   TEXT PRIMARY KEY,
    scene           TEXT NOT NULL,
    version_id      TEXT,
    stat_date       TEXT,
    model           TEXT NOT NULL,
    prompt_version  TEXT NOT NULL,
    context_hash    TEXT NOT NULL,
    request_json    TEXT,
    response_text   TEXT,
    citations_json  TEXT,
    usage_json      TEXT,
    latency_ms      INTEGER,
    status          TEXT NOT NULL,
    error           TEXT,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_feedback (
    generation_id   TEXT PRIMARY KEY,
    rating          INTEGER,
    comment         TEXT,
    created_at      TEXT NOT NULL
);
```

缓存键：`hash(scene + params + version_id + prompt_version)`。  
同一期、同一筛选条件下重复点击“AI 解读”不应重复计费。

---

## 10. 成本、性能与降级

| 项 | 建议 |
| --- | --- |
| 模型 | `deepseek-ai/DeepSeek-V4.1-Flash`（已确认接口可用） |
| 温度 | 0.2，降低发挥 |
| 最大输出 | 1200 tokens |
| 上下文 | 只传压缩后的事实，不传全量明细 |
| 超时 | 45～60s；前端 8s 后显示“仍在生成” |
| 重试 | 最多 1 次；失败即降级 |
| 工具轮次 | 最多 3 轮 |
| 缓存 | 场景解读默认缓存 10 分钟；同版本同参数复用 |
| 用量 | 记录 prompt/completion tokens，按场景统计 |

降级策略：

- AI 不可用 → 显示现有 `insight`，按钮状态变为“AI 暂不可用”。
- AI 超时 → 保留旧内容，不阻塞页面。
- 数字校验失败 → 返回“需复核”版本，或重生成一次。

---

## 11. 安全与合规

- API Key 只放后端环境变量，绝不进入前端 bundle、日志或仓库。
- 不在 prompt 中放无关敏感信息；当前数据为公开基金数据，但仍只传必要字段。
- 用户输入做长度限制与转义；不拼接 SQL。
- 增加简单限流（按会话/IP），防止误刷成本。
- 明确标注“AI 生成，基于系统已计算指标”，不替代官方数据与人工判断。
- 如果 key 曾在公开渠道出现，建议轮换。

---

## 12. 验收标准

- AI 回答中的每个关键数字都能回溯到 FactBundle 的 `fact_id`。
- 回答包含统计截止日、口径、样本/全市场标记。
- 同一问题在相同数据版本下可复现（缓存/审计可查）。
- AI 失败不影响原有看板与确定性结论。
- 保存的研究记录包含引用、模型、prompt 版本与数据版本。
- 不出现投资建议、收益预测、跨分类收益排名。
- 单次场景解读 p95 < 8s，问答 p95 < 15s（不含网络极端情况）。

---

## 13. 不建议的做法

- ❌ 让 LLM 直接生成 SQL 查询数据库。
- ❌ 把整库或全量产品明细塞进 prompt。
- ❌ 让 AI 在没有事实底稿的情况下写“市场点评”。
- ❌ 前端直连 SiliconFlow，暴露 key。
- ❌ 用 AI 结果替代确定性指标或官方口径。
- ❌ 把 AI 输出当作投资建议、产品推荐或收益预测。

---

## 14. 一句话结论

**把 AI 做成“有事实底稿、有引用、可降级、可审计的研究助手”，而不是“会说话的图表”。**  
这既符合本项目“数据可信、分析深入”的产品原则，也最容易做出区别于普通基金看板的优秀功能。
