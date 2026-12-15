# 公募基金产品研究驾驶舱

面向公募基金研究员的数据看板：回答「市场发生了什么变化」「哪些产品/管理人在变化」「同类中处于什么位置」，
而不是把图堆在一起。数据可追溯、口径可复核、更新可重复。

> **数据声明**：当前数据集为真实数据——市场级来自中国证券投资基金业协会（AMAC）官方月报，
> 产品级来自东方财富公开接口的**代表性样本**（1,200 只主产品，规模覆盖率 4.12%；全市场新发为独立公开列表口径）。
> 样本加总不等于全市场，明细结论不代表全市场；不构成投资建议，不提供交易能力。
> **系统只维护一套当前数据，更新时原子替换；不保留历史数据批次，也不提供版本切换。**
> 详见 [`docs/real-data-pipeline.md`](docs/real-data-pipeline.md)。
> 下载项目后如何复现、当前数据源与目录说明见 [`docs/data-sources-and-reproduction.md`](docs/data-sources-and-reproduction.md)。
> 面向非技术听众的业务讲解见 [`docs/product-briefing.md`](docs/product-briefing.md)。

---

## 快速开始

```bash
# 1. 依赖（已安装可跳过）
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cd frontend && npm install && cd ..

# 2. 一键启动（后端 8000 + 前端 5173）
./start.sh

# 或分别启动
cd backend && ../.venv/bin/python -m uvicorn app.main:app --port 8000
cd frontend && npm run dev     # http://127.0.0.1:5173
```

若已有当前数据则直接加载，不会覆盖；若数据库为空，后端会生成一套开发用样例数据（不是当前真实数据），
精确复现请按复现说明放置 `data/processed/dashboard.db`。数据更新入口见「数据中心」。
API 文档：<http://127.0.0.1:8000/docs>

### AI 研究层（可选）

AI 是叠加在已计算指标之上的「可信研究层」：只使用后端构造的 FactBundle，不查库、不写 SQL、不重新算数。
未配置或调用失败时，页面自动回退到 `services/insight.py` 的确定性结论，不影响看板。

```bash
cp .env.example .env
# 编辑 .env，至少填写 SILICONFLOW_API_KEY；.env 已被 .gitignore 忽略
# AI_ENABLED=1
```

- 状态：`GET /api/ai/status`
- 场景化解读：`POST /api/ai/interpret`（market / category / manager / fund / compare_funds / issues）
- 研究问答：`POST /api/ai/chat`（非流式）/ `POST /api/ai/chat/stream`（SSE 流式）
- 前端：页面内「AI 解读」+ 右下角全局「研究助手」抽屉；支持流式回答、工具状态、事实下钻、校验提示、保存为研究记录
- 研究报告页的 AI 研究摘要进入页面自动生成；筛选条件变化后自动重算
- 审计：`ai_generation` 表记录模型、prompt 版本、上下文 hash、引用、工具调用、token、耗时与状态
- 设计说明见 [`docs/ai-integration.md`](docs/ai-integration.md)

### 常用脚本

```bash
.venv/bin/python backend/scripts/smoke_test.py             # 接口冒烟测试（需后端在跑）
.venv/bin/python backend/scripts/live_update.py --preview      # 数据预览：只比对，不改当前数据
.venv/bin/python backend/scripts/live_update.py --limit 1200   # 采集并原子替换当前数据（复现时不要运行）
cd frontend && npm run build                               # 类型检查 + 产物构建
```

---

## 场景与研究问题

| 场景 | 研究问题 | 页面 |
| --- | --- | --- |
| **A. 市场全景** | 市场规模与结构发生了什么变化？变化由哪类产品贡献？ | `市场总览`、`市场专题` |
| **A. 分类专题** | 某类产品的增长是规模扩张还是数量扩张？资金在流入还是流出？ | `市场专题 → 类型结构 / 增长与资金` |
| **A. 管理人格局** | 竞争格局是否变化？谁在上升、谁在下降？ | `市场专题 → 管理人格局`、管理人详情 |
| **B. 产品动态** | 产品池中谁在扩张、谁在收缩？新发市场热度如何？ | `产品研究`、`新发基金` |
| **B. 同业对比** | 在可比同类中，收益、风险、费率处于什么位置？ | `同业对比`、产品详情 |

**本期不做**：境内外/跨境对比（Scenario C）。原因见 [`docs/caliber-decisions.md`](docs/caliber-decisions.md) D7：
币种、市场覆盖与分类口径不一致，强行对比会得出不可复核的结论。

---

## 信息架构

```
市场总览     6 个核心 KPI · 规模趋势 · 分类结构 · 管理人 Top10 · 动态速览 · 结论摘要
市场专题      A1 类型结构 / A2 增长与资金流 / A3 管理人格局（三标签）
产品研究      产品池（筛选/排序/分页/对比勾选/导出）→ 产品详情（净值/规模/同类排名/费率/来源）
新发基金      发行与成立、月度趋势、分类结构、管理人发行排名、发行专题（同比/集中度/TOP 产品）
同业对比      产品对比（归一净值/雷达/指标表）· 管理人对比（规模/排名/结构）
数据中心      数据源 · 质量检查 · 新鲜度 · 更新预览 · 一键更新 · 文件导入 · 口径说明
研究报告      结论生成与留存 · 导出中心 · 口径附录
```

全局筛选（统计期、产品类型、管理人、趋势窗口）写入 URL query，可直接分享复现同一视图。

---

## 交互与钻取

| 汇总指标 | 钻取 |
| --- | --- |
| 市场规模 KPI / 分类结构行 | 该分类产品池（带 `category` 参数） |
| 管理人 Top10 行 | 管理人详情 → 旗下产品 |
| 产品池行 | 产品详情（净值曲线、规模与估算净流入、同类排名、费率、数据来源） |
| 产品详情「同类排名」 | 同业对比（自动带入同类产品） |
| 产品详情风险面板 | 回撤/波动/Sharpe/Calmar，按周频重采样 |
| 新发基金行（样本口径） | 产品详情 / 管理人详情 |
| 新发基金行（全市场口径） | 不下钻；公开列表无稳定产品主键 |

对比选择保存在 `localStorage`（最多 5 个），跨页面保持；对比页也支持 URL 直接指定 `ids` / `mids`。

---

## 技术栈与结构

- 后端：FastAPI + SQLite（单一当前数据集）+ pandas 指标计算；真实数据采集 `pipeline/live/`（AMAC PDF + 东财限流抓取）
- 前端：React 18 + TypeScript + Vite + Tailwind + ECharts

```
backend/app/
  api/          market / funds / datacenter / reports / ai 路由
  pipeline/     sample_generator（样例）· etl（清洗校验）· metrics（指标）· runner（数据编排）
                live/（amac / eastmoney / universe / build / runner：官方源采集与真实数据构建）
  services/     query（查询）· insight（结论生成）
  ai/           配置 · FactBundle · prompt · 模型客户端 · 审计与降级
  schema.sql    20 张表，事实表通过内部数据集标识关联（用户界面不展示版本）
frontend/src/
  pages/        Overview / Research / Funds / FundDetail / Issues / Peers / ManagerDetail / DataCenter / Reports
  components/   Chart（ECharts 封装）· AIInsight · ResearchAssistant · ui（Card/Badge/Tabs/CaliberNote…）
  lib/          api · store（URL 同步筛选）· compare（对比选择）· format
docs/           口径、指标、数据字典、流程
```

---

## 数据与口径要点

| 议题 | 决策 | 详见 |
| --- | --- | --- |
| 基金数量 | 按主产品计数，A/C 不重复计 | D1 |
| 规模 | 期末披露值；市场层与样本层**不相加** | D2 |
| 资金流 | 估算净流入 = 份额变动 × 期初复权净值 | D3 |
| 业绩 | 复权累计净值、同区间、同截止日，不足为空值 | D4 |
| 同类 | 按二级分类分组，跨分类不排名 | D5 |
| QDII/港股通 | 区域标签，不作为可加总分类 | D6 |
| 境外对比 | 本期不做 | D7 |
| 更新 | 原始指纹幂等 + 当前数据原子替换 | D8/D9 |

- 市场层规模 393,204.86 亿元、基金数 14,760 只（AMAC 官方，2026-09-30）；
- 产品明细样本 1,200 只主产品，覆盖 16,211.04 亿元，占官方规模 **4.12%**；
- **产品明细加总 ≠ 行业总规模**，页面分别标注「全市场合计」「样本口径」；
- 所有估算值均标注「估算」，空值显示 `—` 而非 0。

文档：
[业务讲解（非技术版）](docs/product-briefing.md) ·
[数据来源与复现](docs/data-sources-and-reproduction.md) ·
[数据更新演示](docs/update-demo.md) ·
[真实数据接入](docs/real-data-pipeline.md) ·
[指标口径](docs/metric-spec.md) ·
[样例数据范围（历史链路）](docs/sample-data-scope.md) ·
[数据字典](docs/data-dictionary.md) ·
[数据流程](docs/data-pipeline.md) ·
[口径决策](docs/caliber-decisions.md)

---

## 数据更新（两周内可一键完成）

数据中心 → **一键更新数据**：

1. 扫描数据源并采集/读取原始文件；
2. 原始指纹未变 → 幂等跳过（不会重复写入）；
3. 有变化 → 清洗校验 → 重算指标 → **原子替换当前数据集**；
4. 所有页面自动读取当前数据，**无需逐页修改图表**；
5. 质量问题清单随当前数据留档，可在数据中心追溯。

也可通过 `POST /api/data/update`、`backend/scripts/update_data.py` 或上传 CSV 触发。

---

## PRD 交付对照

| 要求 | 实现 |
| --- | --- |
| 至少 2 个研究场景 | A 市场全景 + B 产品动态/同业（C 明确排除并说明理由） |
| 每个场景有明确研究问题 | 各页 `PageHeader` + `InfoHint` 研究问题气泡 + 结论摘要 |
| 总览页 + 专题分析 | `市场总览` + `市场专题`（3 标签） |
| 日期/类型/管理人筛选 | 顶栏全局筛选，写入 URL |
| 至少一次汇总→明细钻取 | KPI/分类→产品池→产品详情→同业对比（多条链路） |
| 同业对比支持选择可比产品/管理人 | 产品池勾选 + 对比页增删 + URL 指定 |
| 数据来源、字段、算法、清洗说明 | `docs/` 九份文档（含业务讲解、真实接入、复现说明与更新演示）+ 页面口径注记 + 导出说明页 |
| 基金数量 / A/C 份额处理 | 主产品口径，基金数与份额数并列（D1） |
| 资金流方法说明 | 估算净流入公式与偏差（D3）；产品级为季度口径（D13） |
| 统一业绩区间与收益口径 | 复权净值 + 同截止日 + ffill/周频（D4） |
| 可重复导入/计算/刷新 | 幂等更新 + 单一数据集原子替换 + 脚本 + API（`docs/data-pipeline.md`） |
| 真实权威数据 | AMAC 官方月报（市场级）+ 东财公开接口样本（产品级），见 `docs/real-data-pipeline.md` |
| 样本与官方口径区分 | 首页显示官方总量与样本覆盖率；样本加总不冒充全市场（D11） |
| 两周内一键更新 | 数据中心 / CLI / API；采集→校验→替换当前数据→看板刷新 |
| 新数据自动出现在图表 | 图表只读当前数据，不硬编码数据（D9） |
