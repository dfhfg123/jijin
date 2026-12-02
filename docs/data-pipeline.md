# 数据流程与更新机制（ETL & Pipeline）

> 真实数据采集链路单独说明：[`real-data-pipeline.md`](real-data-pipeline.md)。
> 本文档描述标准层、清洗校验与更新机制。系统只保留一套当前数据，更新时原子替换；
> 文中 `version_id` 仅为内部关联键，不对外展示，也不保留历史版本。

## 1. 分层

```
data/raw/           原始层（只增不改，视为不可变输入）
  ├─ *.csv          基准文件（样例/人工导入）
  ├─ incoming/*.csv 增量文件（新到数据）
  ├─ live/          真实采集缓存（amac PDF/JSON、eastmoney deep/bulk）
  └─ MANIFEST.json  生成/接收记录

data/processed/
  └─ dashboard.db   加工层（SQLite，单一当前数据集）
```

- **原始层不可变**：任何清洗、映射、修正都不回写原文件，保证可追溯。
- **加工层只保留当前数据**：更新成功后原子替换，不保留历史批次。
- **展示层只读**：页面只查询当前数据，更新后自动刷新。

## 2. 更新流程（一次「一键更新」）

```
扫描原始文件 → 计算指纹(raw_hash) → [指纹未变 → 幂等跳过]
      ↓
解析 CSV（字段别名、类型转换、日期规范化）
      ↓
清洗与校验（6 类规则，见下）→ 写入 data_quality_issue
      ↓
指标计算（市场层 / 产品层 / 管理人 / 业绩 / 贡献）
      ↓
写入当前数据集（维度 + 事实 + 派生 + 质量）
      ↓
原子替换当前数据
      ↓
看板下次请求即拿到新数据，全部图表自动刷新
```

### 幂等控制

- `raw_hash`：对全部原始文件名 + 大小 + 内容哈希做摘要；
- 若与当前数据指纹一致且非 `force` 模式 → 直接返回成功并标记「幂等跳过」；
- 因此重复点击「一键更新」不会重复写入。

### 事务与失败处理

- 写入在独立 SQLite 事务中完成，失败则整体回滚，当前数据不受影响；
- 运行记录 `ingest_run` 记录阶段、进度、日志与错误堆栈，失败可在数据中心查看；
- 失败不会导致看板空白：页面继续读取当前数据。

### 真实数据入口

- 页面「数据中心」：数据预览 / 采集并更新数据；
- `POST /api/data/live/preview`、`POST /api/data/live/update`；
- 真实链路复用本文的标准层、`source_snapshot`、`coverage_stat`、`reconciliation_result`，
  不改变看板读取当前数据的方式。

## 3. 清洗与校验规则

| 类别 | 规则 | 处理 |
| --- | --- | --- |
| 字段 | 必需列存在性、类型转换失败 | 整表读取失败则终止并报错 |
| 日期 | 无法解析、越界日期（如 13 月） | 置空 + `INVALID_*`（error） |
| 重复 | 业务键重复（市场/产品/份额/月度明细） | 保留后到记录 + `DUPLICATE_*`（warn） |
| 缺失 | 管理人名称、成立日缺失 | 填默认值并标注（warn/info） |
| 异常值 | 规模/份额为负、净值 ≤ 0 | 剔除该行 + `INVALID_*`（error） |
| 参照完整性 | 明细指向不存在的产品/份额 | 剔除或标记 `ORPHAN_*` |
| 分类归一 | 别名（股票型/固收类）→ 标准分类 | 映射 + `CATEGORY_ALIAS_MAPPED`（info） |
| 未识别分类 | 无法映射 | 归入「其他基金」+ `CATEGORY_UNKNOWN`（warn） |

**原则**：错误级数据不进指标；对应指标显示为空值（`—`）而不是 0，避免「缺数据被当成 0」。
所有问题记录写入 `data_quality_issue`，随当前数据留存。

## 4. 指标计算顺序

1. `market_monthly_facts` → 全市场分类月度事实
2. `market_total_facts` → 全市场合计（数量、规模、份额、环比、同比）
3. `fund_monthly_facts` → 份额月度规模与**估算净流入**
4. `fund_perf_facts` → 区间收益、年化波动、最大回撤、同类排名（依赖净值）
5. `manager_rank_facts` → 管理人规模、非货币规模、排名、排名变化
6. `manager_category_mix` → 管理人分类结构
7. `category_contribution_facts` → 规模变化与贡献率（mom / yoy / ytd）

计算全部在 pandas 内完成，结果一次性批量写入 SQLite（`executemany`），
样例规模（约 35 万条指标）重建耗时约 2–3 秒。

## 5. 触发方式

| 方式 | 入口 | 说明 |
| --- | --- | --- |
| 页面按钮 | 数据中心 → 数据预览 / 采集并更新数据 | 后台线程执行，前端轮询运行记录 |
| HTTP API | `POST /api/data/update`、`POST /api/data/update/preview` | 可接入调度器 |
| 命令行 | `backend/scripts/live_update.py [--preview]` | 适合 cron / 手动补数 |
| 文件导入 | 数据中心 → 上传 CSV（`POST /api/data/import`） | 写入 `data/raw/incoming/`，随后执行更新 |

建议调度：每月市场数据发布后执行一次；日常净值可每周增量更新。

## 6. 新增一个指标需要改哪里

1. `backend/app/pipeline/metrics.py` 增加计算函数；
2. `build_all()` 中注册；
3. 若需新表，在 `schema.sql` 增加 DDL，并纳入当前数据集写入；
4. `backend/app/pipeline/runner.py` 的 `_write_version` 写入该表；
5. `backend/app/services/query.py` + 对应 API 路由暴露；
6. 前端 `lib/api.ts` 加类型，页面消费。

**不需要**修改任何已有图表配置：只要数据写入当前数据集，页面会自动读到新数据。
