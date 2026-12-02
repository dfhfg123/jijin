# 真实数据接入（AMAC 官方 + 东方财富公开接口）

> 当前数据集：统计截止 `2026-09-30`。系统只维护一套当前数据，更新时原子替换。
> 市场级为**官方行业统计口径**；产品级为**代表性样本**，样本加总不等于全市场。

## 1. 为什么是「官方基础源 + 公开接口补齐产品级」

| 层级 | 数据源 | 能提供什么 | 不能提供什么 |
| --- | --- | --- | --- |
| 市场级 | 中国证券投资基金业协会（AMAC）「公募基金市场数据」月报 PDF | 全市场基金数量、份额、规模、六分类结构、管理人数量 | 单只产品明细、净值、基金经理 |
| 产品级 | 东方财富 · 天天基金公开页面/接口 | 基金名录、最新净值、季度规模/份额/申赎、费率、新发、经理映射 | 官方授权、全量历史月度规模 |
| 官方产品补充 | 证监会 EID（仅 POC） | 官方产品名录/公告/最新估值日净值 | 历史净值序列、月度规模 |
| 生产替换 | Wind / Choice / iFinD / 聚源 | 完整产品级历史、月度份额、申赎、持仓 | 需采购授权 |

结论：**市场级直接使用 AMAC 官方值**；产品级用东财样本做产品/经理/同业研究，并在页面明确标注覆盖率。
不应把东财样本加总后冒充行业总量；也不应把 AMAC 总量拆分到样本产品。

## 2. 官方市场层

### 2.1 源地址与解析

- 列表页：<https://www.amac.org.cn/sjtj/tjbg/gmjj/>（`index_N.html` 分页）
- 最新报告（2026-09）：`.../202610/P020261028612999638714.pdf`
- 解析器：`backend/app/pipeline/live/amac.py`
  - 下载 PDF 到 `data/raw/live/amac/YYYY-MM.pdf`；
  - 解析为 `data/raw/live/amac/YYYY-MM.json`；
  - 保存 `source_snapshot`：URL、发布时间、内容 SHA256、解析器版本。

### 2.2 官方口径（2026-09-30）

| 指标 | 官方值 |
| --- | --- |
| 基金管理人 | 165 家 |
| 基金数量（主产品） | 14,760 只 |
| 基金份额 | 339,801.32 亿份 |
| 基金规模 | 393,204.86 亿元 |
| 股票型 | 4,018 只 / 47,897.65 亿元 |
| 债券型 | 4,030 只 / 126,359.55 亿元 |
| 货币市场型 | 358 只 / 158,030.61 亿元 |
| 混合型 | 5,094 只 / 38,688.42 亿元 |
| FOF | 670 只 / 3,202.01 亿元 |
| 其他（含 QDII 346 只 / 10,348.92 亿元） | 590 只 / 19,026.62 亿元 |

### 2.3 口径切换（关键）

- **2025-11 起**：AMAC 月报按六分类（股票/债券/货币/混合/FOF/其他）披露，写入 `fact_market_monthly.format='six_category'`。
- **2025-10 及更早**：按封闭式/开放式披露，写入 `fact_market_legacy_monthly`，**不与六分类相加**。
- 看板六分类图表只取 `format='six_category'`；旧口径单独在数据中心展示。
- `fact_market_total_monthly` 保存每期官方合计，环比/同比均以官方合计计算。

## 3. 产品级样本

### 3.1 东财端点

| 用途 | 端点/页面 | 落库 |
| --- | --- | --- |
| 基金名录 | `fund.eastmoney.com/js/fundcode_search.js` | 简称/全称/类型/拼音 |
| 最新净值全量 | 天天基金公开净值页 | `fact_fund_latest`（约 25,328 个份额类别） |
| 单只历史净值 | `fund.eastmoney.com/pingzhongdata/{code}.js` | `fact_fund_nav`（复权累计净值） |
| 季度规模/份额/申赎 | `fundf10.eastmoney.com/FundArchivesDatas.aspx?type=gmbd&mode=0&code=` | `fact_fund_monthly`（`period_type='quarter'`） |
| 费率 | 基金档案页 | `dim_share_class`（管理费/托管费） |
| 新发 | 新发基金页 | `fact_issue` |
| 经理映射 | 基金经理页 | `dim_manager` / `dim_fund.manager_person` |
| 公司规模 | 基金公司页 | 参考，不直接替代 AMAC 管理人数量 |

### 3.2 样本选择

`backend/app/pipeline/live/universe.py`：

1. 以 `(基金公司 + 归一化基础简称)` 归并主产品，A/C 份额不重复；
2. `fund_id = "F" + 代表 A 类代码`，`share_id = "S" + 代码`；
3. 选择顺序：先按公司覆盖（上限 `limit × 0.55`），再按分类配额补齐稀缺分类
   `MMF → FOF → OTHER → EQUITY → HYBRID → BOND`，最后按稳定排序填满；
4. 排序键固定为 `category_code + fund_code`，保证同输入可复现。

当前 `limit=1200` 的样本：1,200 只主产品 / 2,338 个份额，
覆盖规模 16,211.04 亿元，占官方全市场 **4.12%**；六个一级分类均有覆盖。

### 3.3 限流与断点续跑

- `Fetcher(min_interval=0.28, timeout=30)`；逐只深度抓取 **2 线程**；
- 429/514 指数退避 + 重试；实测 8 线程 × 200 只会产生大量 514，2 线程 0 错误；
- 深度结果按代码缓存到 `data/raw/live/eastmoney/deep/{code}.json`，
  再次运行只抓新增代码（断点续跑）；
- 批量端点按日缓存到 `data/raw/live/eastmoney/bulk/YYYY-MM-DD/`。

## 4. 表映射

| 标准表 | 真实数据来源 | 粒度/说明 |
| --- | --- | --- |
| `fact_market_monthly` | AMAC 六分类 | 月 × 一级分类；数量/份额/规模；`format` 标记口径 |
| `fact_market_total_monthly` | AMAC 合计 | 月 × 全市场；官方合计、同比 |
| `fact_market_legacy_monthly` | AMAC 旧口径 | 月 × 封闭/开放/子类；仅历史对照 |
| `dim_manager` | 东财经理/公司 | 样本涉及的管理人；`manager_id` md5 稳定生成 |
| `dim_fund` | 东财名录 + 深度 | 主产品；全称、成立日、经理、区域标签 |
| `dim_share_class` | 东财名录/费率 | 份额类别；A/C、币种、后端标记 |
| `fact_fund_monthly` | 东财 `gmbd` | 主产品 × 季度；规模/份额/申购/赎回；`flow_method='(申购份额-赎回份额)×期末单位净值'` |
| `fact_fund_nav` | 东财 `pingzhongdata` | 份额 × 日；单位净值/复权累计净值；`source='EASTMONEY'` |
| `fact_fund_latest` | 东财全量净值 | 份额 × 最新估值日快照（约 25,328 行） |
| `fact_fund_perf` | 由 NAV 计算 | 区间收益/波动/回撤；同一区间、复权累计 |
| `fact_manager_rank` | 由产品样本汇总 | 季度 × 管理人；非货币规模/排名 |
| `fact_issue` | 东财新发 | 样本命中的发行/成立事件（96 条） |
| `fact_issue_market` | 东财 `new_funds.csv` | 全市场份额级披露，按 `group_key` 去重后 3,768 主产品 |
| `coverage_stat` | 计算 | 分类/总量：样本只数、样本规模、官方值、覆盖率 |
| `reconciliation_result` | 计算 | 六分类加总、样本≤官方、规模正数 |
| `source_snapshot` | 采集 | 每次请求的 URL、时间、SHA256、行数、解析器版本 |

## 5. 一次数据更新

```
AMAC 月报列表 → 下载/解析 80 期 PDF（2020-02 ~ 2026-09）
      ↓
东财批量端点（名录/最新净值/公司/新发/经理映射）
      ↓
选择 1,200 只样本 → 逐只深度抓取（限流 + 缓存）
      ↓
清洗/校验/分类归一 → 指标计算 → `coverage_stat` / `reconciliation_result`
      ↓
原子替换当前数据集（不保留历史批次）
      ↓
对账失败则不替换；通过则刷新看板
```

### 5.1 入口

- 页面：**数据中心 → 数据预览 / 采集并更新数据**
- API：
  - `POST /api/data/live/preview`：构建临时结果并返回差异，不改当前数据；
  - `POST /api/data/live/update`：后台执行采集，成功后替换当前数据；
- 命令行：

```bash
# 采集并激活（默认 1,200 只样本 / 90 期月报）
../.venv/bin/python backend/scripts/live_update.py
# 只预览，不改当前数据
../.venv/bin/python backend/scripts/live_update.py --preview
# 小样本验收（只预览，不改当前数据）
../.venv/bin/python backend/scripts/live_update.py --limit 300 --amac-months 45 --preview
```

### 5.2 幂等与失败保护

- 采集前计算原始内容指纹 `raw_hash`；指纹相同且非强制时，预览直接标记 `same_as_active`；
- 成功后原子替换当前数据集，**不保留历史批次，也不提供版本切换**；
- 失败运行记录 `ingest_run`，当前数据保持不变，看板不会空白；
- 若需要保留更新前的数据，应在执行更新前备份 `dashboard.db`。

## 6. 质量与对账

| 检查 | 规则 | 失败处理 |
| --- | --- | --- |
| `SIX_CATEGORY_SUM` | 六分类规模加总 = 官方合计，误差 < 0.05% | 不替换当前数据 |
| `TRACKED_LE_OFFICIAL` | 样本规模 ≤ 官方全市场 | 不激活 |
| `FUND_SCALE_POSITIVE` | 季度规模/份额/净值 > 0 | 剔除异常行 |
| 字段/日期/分类 | 缺失、无法解析、未知分类 | 置空/归一/记录 `data_quality_issue` |

当前数据：错误 0，警告 2（80 只缺少成立日、2 条发行日期异常），提示 1（QDII 子类归入其他）。
所有问题可在「数据中心 → 质量检查 / 质量问题清单」查看。

## 6.1 数据新鲜度与覆盖 SLA

`GET /api/data/freshness` 以当前数据为对象，只读计算以下检查项；不写表、不改当前数据。

| 检查项 | 数据来源 | 阈值（默认） | 状态含义 |
| --- | --- | --- | --- |
| `amac_market` | `fact_market_monthly` / `fact_market_total_monthly` 最大期末日 | 90 天关注 / 180 天异常 | 市场月报是否滞后 |
| `product_scale` | `fact_fund_monthly` 最大统计期 | 180 / 240 天 | 季度规模是否过期 |
| `nav_snapshot` | `fact_fund_nav` 最大净值日，回退 `fact_fund_latest` | 10 / 30 天 | 净值是否及时 |
| `sample_coverage` | `coverage_stat(scope='total')` | <5% 关注 / <2% 异常 | 产品样本代表性 |
| `manager_coverage` | `coverage_stat(scope='manager')` | <95% / <80% | 管理人覆盖家数 |
| `quality` | `dataset_version.quality_json` | error=0 | 质量问题不升级 warning |
| `reconciliation` | `reconciliation_result` | 全部 pass | 官方口径对账 |
| `ingest_run` | 最近 `status='success'` 运行 | 48 / 168 小时 | 采集链路是否在运行 |

阈值定义在 `backend/app/api/datacenter.py::FRESHNESS_THRESHOLDS`，可按运营节奏调整。
页面对应「数据中心 → 数据 SLA → 新鲜度与覆盖检查」。

## 6.2 全市场新发事件表（`fact_issue_market`）

页面「新发与成立」默认展示**全市场公开新发列表**，与产品明细样本分开存储，避免把 1,200 只样本的新发数量误当成全市场。

- 原始文件：`data/raw/live/eastmoney/bulk/<date>/new_funds.csv`；
- 解析全部行（当前：7,313 条份额级披露，去重后 3,768 只主产品）；
- 去重键 `group_key = 发行公司 + 去份额后缀后的产品名`，A/C 份额合并计数；
- `募集份额` 取该组披露值，避免 A/C 重复加总；
- 事件按事件发生日归属，且 `issue_start` / `establish_date` 均不得超过统计截止日；
- `scope=market` 无产品详情下钻；`scope=sample` 才使用 `fact_issue` 的 96 条样本命中事件。

口径差异会显示在页面顶部：全市场列表来源东方财富天天基金，不是 AMAC 官方统计；产品样本口径只覆盖跟踪样本。

## 6.3 发行专题与导出

`GET /api/issues/analysis?stat_date=&months=24&category=&manager_id=` 在全市场新发列表上计算：

- 近 24 个月月度发行/成立事件与成立募集规模；
- 近 12 个月同比、平均单只募集、峰值月份；
- 分类募集结构与 TOP 产品；
- 管理人募集规模集中度（TOP5 / TOP10 / HHI）。

页面「新发与成立」在全市场口径下追加「B4 · 发行专题」；产品样本口径不展示该专题，避免混用。

`GET /api/reports/export/issues` 导出五个工作表：月度趋势、分类结构、头部产品、管理人集中度、口径说明。

## 7. 已知限制与生产化建议

1. **产品级是样本**：1,200 只 / 4.12% 规模，不能外推为全市场；管理人名次仅样本口径。
2. **规模频率是季度**：东财 `gmbd` 为季度数据，月度资金流不可得；
   当前以 `(季度申购份额 − 季度赎回份额) × 期末单位净值` 估算净流入，页面已改为季度口径；
   `gmbd` 中混入的成立日/临时公告日伪季度行已在解析层剔除。
3. **最新净值只有快照**：官方/东财都只保证最新估值日，历史净值靠逐只抓取，需从上线日起持续累积。
4. **SQLite 全量复制不可持续**：真实全量（约 2.8 万份额 × 10 年）应改为分区/增量 + 分析型数据库；
   当前 SQLite 适合演示与验收。
5. **授权**：东财公开接口仅用于研究演示；正式生产必须替换为持牌数据商，保留 `source_snapshot` 与授权说明。
6. **管理人数量口径**：首页 165 家为 AMAC 官方；东财公司页 215 家为「天天基金口径」，用于产品归属/公司对比，不混用。

## 8. 验收核对（当前数据）

```bash
curl -s localhost:8000/api/market/overview | jq '.kpis[] | {key,value,unit,mom_pct}'
curl -s localhost:8000/api/data/coverage | jq '.items[] | {scope,key,tracked_count,official_count,coverage_pct}'
curl -s localhost:8000/api/data/reconciliation | jq '.items[] | {check_code,status,diff_pct}'
curl -s localhost:8000/api/data/latest | jq '{total,first:.items[0]}'
```

预期：总规模 `393204.86` 亿元、基金数 `14760`、份额 `339801.32` 亿份、
非货币 `235174.25` 亿元、管理人 `165`、样本覆盖率 `4.12%`；三项对账全部 `pass`。
