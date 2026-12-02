# 数据字典（Data Dictionary）

物理模型：SQLite，单文件 `data/processed/dashboard.db`。
系统只保留一套当前数据集。业务表仍带 `version_id` 作为内部关联键，但正常运行时只有一行 `status='active'`；
用户界面不展示版本，也不提供版本切换或历史版本回滚。

## 0. 表清单

| 表 | 类型 | 粒度 | 行数量级（样例） |
| --- | --- | --- | --- |
| `dataset_version` | 元数据 | 当前数据集 | 1 |
| `ingest_run` | 元数据 | 运行批次 | 每次更新 1 行 |
| `data_source` | 元数据 | 数据源 | 4 |
| `data_quality_issue` | 元数据 | 数据集 × 规则 | ≤ 13 |
| `research_note` | 应用数据 | 研究记录 | 用户产生 |
| `dim_category` | 维度 | 分类 | 24 |
| `dim_manager` | 维度 | 管理人 | 163（当前） |
| `dim_fund` | 维度 | 主产品 | 1,200（当前） |
| `dim_share_class` | 维度 | 份额类别 | 2,338（当前） |
| `fact_market_monthly` | 事实 | 分类 × 月 | 66（2025-11 起 11 期 × 6 类） |
| `fact_market_total_monthly` | 事实 | 月 | 80 |
| `fact_market_legacy_monthly` | 事实 | 月 × 旧口径段 | 479 |
| `fact_fund_monthly` | 事实 | 主产品 × 季度 | 26,444 |
| `fact_fund_nav` | 事实 | 份额 × 净值日 | 2,533,238 |
| `fact_fund_latest` | 事实 | 份额 × 最新估值日 | 25,328 |
| `fact_fund_perf` | 派生 | 份额 × 统计期 | 1,162 |
| `fact_issue` | 事实 | 发行事件（样本命中） | 96 |
| `fact_issue_market` | 事实 | 全市场新发/成立事件（份额级披露、主产品去重） | 7,313（3,768 主产品） |
| `fact_manager_rank` | 派生 | 管理人 × 季度 | 3,572 |
| `fact_manager_category_mix` | 派生 | 管理人 × 分类 × 期 | 358 |
| `fact_category_contribution` | 派生 | 区间 × 分类 | 18 |
| `source_snapshot` | 元数据 | 采集请求 | 85 |
| `coverage_stat` | 派生 | 数据集 × 分类/总量 | 8 |
| `reconciliation_result` | 派生 | 数据集 × 检查 | 3 |

---

## 1. 当前数据集与运行

### dataset_version

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `version_id` | TEXT PK | 内部数据集标识，不在界面展示 |
| `version_no` | INTEGER | 内部顺序号，不在界面展示 |
| `label` | TEXT | 数据集说明，如「真实数据 · 2026-09-30 · AMAC+东方财富」 |
| `stat_period` | TEXT | 统计期末（YYYY-MM-DD） |
| `created_at` | TEXT | 加工完成时间 |
| `raw_hash` | TEXT | 原始文件指纹；相同则跳过重算（幂等） |
| `status` | TEXT | 正常运行时固定为 `active` |
| `source_summary` | JSON | 本次使用的数据源与文件 |
| `quality_json` | JSON | 质量检查摘要（error/warn/info 计数） |
| `profile_json` | JSON | 画像：官方期间、样本只数/份额、覆盖率、规模等 |
| `is_sample` | INTEGER | 1 = 样例数据；0 = 真实数据 |
| `notes` | TEXT | 口径与来源备注 |

### ingest_run

| 字段 | 说明 |
| --- | --- |
| `run_id` | `R...`（更新）/ `P...`（预览） |
| `version_id` | 成功后关联的当前数据集 |
| `mode` | `full` / `incremental` / `preview` / `file_import` |
| `trigger` | `manual` / `api` / `cli` |
| `status` | `running` / `success` / `failed` |
| `stage` | 当前阶段文案 |
| `progress` | 0–100 |
| `log` | 日志或错误堆栈 |
| `stats_json` | 本次行数、清洗统计、数据画像、对账结果 |
| `preview_json` | 预览差异（新增/更新/剔除/未变化） |
| `mode` | 样例链路 `full/incremental`；真实链路 `live` |

### data_quality_issue

| 字段 | 说明 |
| --- | --- |
| `rule_code` | 规则码，见 `docs/metric-spec.md` 第 5 节 |
| `severity` | `error` / `warn` / `info` |
| `affected_rows` | 命中行数 |
| `message` | 中文说明 |
| `sample` | 触发样本（JSON，最多数条） |

---

## 2. 维度表

### dim_fund（主产品）

| 字段 | 说明 |
| --- | --- |
| `fund_id` | 主产品 ID（`F003995`），**统计「基金数量」的最小去重单位** |
| `fund_code` | 常用基金代码（6 位） |
| `fund_name` | 基金全称 |
| `category_code` | 一级分类（EQUITY/HYBRID/BOND/MMF/FOF/OTHER） |
| `sub_category` | 二级分类，**同类排名的分组依据** |
| `manager_id` / `manager_name` | 管理人 |
| `inception_date` | 成立日 |
| `is_index` | 是否指数产品 |
| `region` | 投资区域标签：境内 / QDII / 港股通（**标签，不与分类相加**） |
| `is_money_market` | 是否货币基金（排名时剔除） |
| `status` | 存续 / 清盘 / 合并 |

### dim_share_class（份额类别）

| 字段 | 说明 |
| --- | --- |
| `share_id` | 份额 ID（`S003995A`） |
| `fund_id` | 所属主产品 |
| `share_code` | 份额代码（净值查询用） |
| `share_class` | A / C / E / I 等 |
| `mgmt_fee` | 管理费率 %/年 |
| `custody_fee` | 托管费率 %/年 |
| `sales_service_fee` | 销售服务费率 %/年 |
| `subscription_fee` | 申购费率 % |
| `redemption_fee` | 赎回费率 % |

### dim_manager

| 字段 | 说明 |
| --- | --- |
| `manager_id` | `M001` |
| `manager_name` | 管理人全称 |
| `short_name` | 简称 |
| `established_date` | 成立日期 |

### dim_category

| 字段 | 说明 |
| --- | --- |
| `category_code` | 分类编码 |
| `category_name` | 中文名 |
| `level` | 1 = 一级，2 = 二级 |
| `parent_code` | 二级分类的父级 |
| `is_money_market` | 货币基金标记 |

---

## 3. 市场层事实（官方行业口径）

### fact_market_monthly

| 字段 | 说明 |
| --- | --- |
| `stat_date` | 期末日 |
| `category_code` | 一级分类 |
| `fund_count` | 主产品数量 |
| `share_count` | 份额数量 |
| `aum_yi` | 资产净值（亿元） |
| `shares_yi` | 份额（亿份） |
| `source` | 数据来源标识 |

> 分类合计 = 全市场总量。此表是 KPI、结构占比、贡献率的**唯一分母来源**。

### fact_market_total_monthly

| 字段 | 说明 |
| --- | --- |
| `stat_date` | 期末日 |
| `fund_count` / `share_count` | 全市场数量 |
| `aum_yi` / `shares_yi` | 全市场规模/份额 |
| `manager_count` | 管理人数量 |
| `non_money_aum_yi` | 非货币规模 |
| `mom_aum_pct` / `yoy_aum_pct` | 环比/同比（预计算，避免前端重复算） |

---

## 4. 产品层事实（代表性样本）

### fact_fund_monthly

| 字段 | 说明 |
| --- | --- |
| `stat_date` | 期末日 |
| `share_id` / `fund_id` | 份额 / 主产品 |
| `aum_yi` | 基金级季报规模（亿元），每个主产品保留一行代表份额 |
| `shares_yi` | 份额（亿份） |
| `nav` / `nav_accum` | 单位净值 / 复权累计净值 |
| `period_type` | 真实数据为 `quarter`，样例链路为 `month` |
| `net_inflow_yi` | **估算**净流入：优先 `(申购份额−赎回份额)×期末单位净值`，缺失时回退份额变动×期初复权净值 |

### fact_fund_nav

| 字段 | 说明 |
| --- | --- |
| `share_id` | 份额 |
| `nav_date` | 净值日期 |
| `nav_accum` | 复权累计净值（收益计算唯一口径） |

### fact_fund_perf（派生）

| 字段 | 说明 |
| --- | --- |
| `stat_date` | 统计截止日 |
| `ret_1m/3m/6m/1y/ytd/since_inception` | 区间收益（%） |
| `ann_vol_1y` | 年化波动率（%） |
| `max_drawdown_1y` | 近一年最大回撤（%） |
| `peer_group` | 同类分组（= 二级分类） |
| `peer_rank` / `peer_count` | 同类排名 / 样本数 |
| `peer_percentile` | 同类分位（越高越好） |

### fact_issue

| 字段 | 说明 |
| --- | --- |
| `issue_id` | 发行事件 ID |
| `fund_id` / `manager_id` / `category_code` | 关联维度 |
| `issue_start` / `issue_end` | 募集起止 |
| `establish_date` | 成立日（空 = 未成立） |
| `raised_amount_yi` | 募集规模（亿元） |
| `status` | 发行中 / 已成立 / 募集失败 |

> 真实数据下 `fact_issue` 只保留 1,200 只跟踪样本命中的新发事件，不代表全市场新发数量。

### fact_issue_market

| 字段 | 说明 |
| --- | --- |
| `issue_id` | 事件 ID（`IM` + 基金代码 + 募集起始日） |
| `fund_code` / `fund_name` | 份额级披露代码与简称 |
| `group_key` | 去重键：发行公司 + 去份额后缀产品名；A/C 合并计数 |
| `manager_name` / `manager_person` | 发行公司 / 基金经理（公开列表文本，不做外键） |
| `category_code` / `category_text` | 六分类映射 / 原始基金类型 |
| `issue_start` / `issue_end` | 集中认购期起止 |
| `establish_date` | 公告成立日 |
| `raised_amount_yi` | 募集份额（亿元，按披露值） |
| `status` | 发行中 / 已成立 / 已结束待成立 |
| `source` / `source_url` | `EASTMONEY_NEW_FUNDS` / 公开列表页 |

> 全市场公开列表与实际产品明细样本是两套口径：前者用于观察发行节奏，不能与样本规模、样本新发数量相加。

---

## 5. 派生聚合表

### fact_manager_rank

| 字段 | 说明 |
| --- | --- |
| `stat_date` / `manager_id` | 粒度 |
| `aum_yi` / `non_money_aum_yi` | 总规模 / 非货币规模 |
| `fund_count` / `share_count` | 产品数 / 份额数 |
| `rank` / `prev_rank` | 本期 / 上期排名 |
| `rank_change` | 正数 = 排名上升 |
| `market_share_pct` | 占样本合计规模比 |

### fact_manager_category_mix

`manager_id × category_code` 的规模与产品数，用于管理人「股债结构」判断。

### fact_category_contribution

| 字段 | 说明 |
| --- | --- |
| `period_type` | `mom` / `yoy` / `ytd` |
| `period_start` / `period_end` | 区间 |
| `aum_start` / `aum_end` / `delta_aum` | 起止与变化量 |
| `contribution_pct` | 贡献率（分母为全市场净变化） |
| `growth_pct` | 区间增长率 |

---

## 5A. 真实数据扩展表

### fact_fund_latest（最新净值快照）

| 字段 | 说明 |
| --- | --- |
| `stat_date` | 最新估值日（全市场统一） |
| `share_id` / `share_code` | 份额标识 / 6 位代码 |
| `fund_id` | 仅深度样本有值；全量快照可为空 |
| `fund_name` | 东财简称 |
| `category_code` | 归一后的六分类 |
| `nav` / `nav_accum` | 单位净值 / 累计净值 |
| `daily_return` | 日涨跌（%） |
| `purchase_status` / `redemption_status` | 申购/赎回状态 |
| `fee_pct` | 申购费（%） |
| `source` | `EASTMONEY` |

### fact_market_legacy_monthly（旧口径）

| 字段 | 说明 |
| --- | --- |
| `stat_date` | 月末 |
| `segment_code` | `CLOSED` / `OPEN` / 子类（股票/混合/债券/货币/QDII） |
| `fund_count` / `shares_yi` / `aum_yi` | 数量 / 份额 / 规模 |
| `source` | `AMAC` |

> 2025-11 前 AMAC 按封闭/开放披露；该表只用于历史对照，不与六分类相加。

### source_snapshot（采集证据）

| 字段 | 说明 |
| --- | --- |
| `source_id` | `AMAC` / `EASTMONEY` |
| `url` | 原始 URL |
| `fetched_at` / `published_at` | 抓取 / 发布 |
| `content_sha256` | 内容哈希（幂等/追溯） |
| `rows` | 解析行数 |
| `parser_version` | 解析器版本 |
| `note` | 报告名/端点说明 |
| `version_id` | 内部数据集关联键（可空） |

### coverage_stat / reconciliation_result

- `coverage_stat`：`scope`（category/total/manager）× `key`，记录样本只数、样本规模、官方值、覆盖率。
- `reconciliation_result`：`check_code`（`SIX_CATEGORY_SUM` / `TRACKED_LE_OFFICIAL` / `FUND_SCALE_POSITIVE`）、
  `status`、`expected`、`actual`、`diff_pct`、`message`；失败时不替换当前数据。

### 真实数据下的字段扩展

| 表 | 新增字段 |
| --- | --- |
| `fact_market_monthly` | `format`（six_category/closed_open）、`is_subtotal`、`source_url`、`published_at` |
| `fact_market_total_monthly` | `format`、`source_url`、`published_at` |
| `fact_fund_monthly` | `period_type`（quarter/month）、`subscribe_yi`、`redeem_yi`、`flow_method` |
| `fact_fund_nav` | `nav_unit`、`source` |
| `dim_fund` | `full_name`、`manager_person`、`region` |
| `dim_share_class` | `currency`、`is_backend` |
| `data_source` | `license_note`、`last_attempt_at` |

---

## 6. 应用表

### research_note

| 字段 | 说明 |
| --- | --- |
| `note_id` | 记录 ID |
| `title` | 结论标题 |
| `scenario` | market / category / manager / peer |
| `filters_json` | 保存时的筛选条件（统计期、分类、管理人） |
| `data_version` | 历史字段；当前不写入 |
| `stat_period` | 统计期 |
| `summary` | 结论正文 |
| `metrics_json` | 关键指标快照 |
| `created_at` | 保存时间 |

### data_source

数据源登记表：`source_id`、`source_name`、`source_type`、`layer`、`coverage`、`url`、`update_freq`、`last_success_at`、`status`。
用于「数据中心 → 数据源」展示与导出文件的来源声明。
