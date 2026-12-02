# 真实数据接入（AMAC 官方 + 东方财富公开接口）

> 当前生效版本：`V012-20261202121552`，统计截止 `2026-09-30`。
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
| `fact_issue` | 东财新发 | 发行/成立事件 |
| `coverage_stat` | 计算 | 分类/总量：样本只数、样本规模、官方值、覆盖率 |
| `reconciliation_result` | 计算 | 六分类加总、样本≤官方、规模正数 |
| `source_snapshot` | 采集 | 每次请求的 URL、时间、SHA256、行数、解析器版本 |

## 5. 一次「采集并生成新版本」

```
AMAC 月报列表 → 下载/解析 80 期 PDF（2020-02 ~ 2026-09）
      ↓
东财批量端点（名录/最新净值/公司/新发/经理映射）
      ↓
选择 1,200 只样本 → 逐只深度抓取（限流 + 缓存）
      ↓
清洗/校验/分类归一 → 指标计算 → `coverage_stat` / `reconciliation_result`
      ↓
写新 dataset_version（不覆盖旧版本）
      ↓
对账失败则 activate=False；通过则切换 active
```

### 5.1 入口

- 页面：**数据中心 → 真实数据接入 → 采集并生成新版本**
- API：
  - `POST /api/data/live/preview`：构建临时版本并返回 diff，不切换；
  - `POST /api/data/live/update`：后台执行采集，`activate` 默认 true；
- 命令行：

```bash
# 采集并激活（默认 1,200 只样本 / 90 期月报）
../.venv/bin/python backend/scripts/live_update.py
# 只预览，不写版本
../.venv/bin/python backend/scripts/live_update.py --preview
# 小样本验收
../.venv/bin/python backend/scripts/live_update.py --limit 300 --amac-months 45 --no-activate
```

### 5.2 幂等、版本与回滚

- 采集前计算原始内容指纹 `raw_hash`；指纹相同且非强制时，预览直接标记 `same_as_active`；
- 每次更新写入新 `dataset_version`，版本号共享 `V001…` 序列；
- 旧版本归档保留，数据中心可一键切回（含样例版本）；
- 失败运行记录 `ingest_run`，看板继续读取上一个生效版本，不会空白。

## 6. 质量与对账

| 检查 | 规则 | 失败处理 |
| --- | --- | --- |
| `SIX_CATEGORY_SUM` | 六分类规模加总 = 官方合计，误差 < 0.05% | 不激活新版本 |
| `TRACKED_LE_OFFICIAL` | 样本规模 ≤ 官方全市场 | 不激活 |
| `FUND_SCALE_POSITIVE` | 季度规模/份额/净值 > 0 | 剔除异常行 |
| 字段/日期/分类 | 缺失、无法解析、未知分类 | 置空/归一/记录 `data_quality_issue` |

当前 V012：错误 0，警告 2（80 只缺少成立日、2 条发行日期异常），提示 1（QDII 子类归入其他）。
所有问题可在「数据中心 → 质量检查 / 质量问题清单」查看。

## 7. 已知限制与生产化建议

1. **产品级是样本**：1,200 只 / 4.12% 规模，不能外推为全市场；管理人名次仅样本口径。
2. **规模频率是季度**：东财 `gmbd` 为季度数据，月度资金流不可得；
   当前以 `(季度申购份额 − 季度赎回份额) × 期末单位净值` 估算净流入，页面已改为季度口径；
   `gmbd` 中混入的成立日/临时公告日伪季度行已在解析层剔除。
3. **最新净值只有快照**：官方/东财都只保证最新估值日，历史净值靠逐只抓取，需从上线日起持续累积。
4. **SQLite 全版本复制不可持续**：真实全量（约 2.8 万份额 × 10 年）应改为分区/增量 + 分析型数据库；
   当前 SQLite 适合演示与验收。
5. **授权**：东财公开接口仅用于研究演示；正式生产必须替换为持牌数据商，保留 `source_snapshot` 与授权说明。
6. **管理人数量口径**：首页 165 家为 AMAC 官方；东财公司页 215 家为「天天基金口径」，用于产品归属/公司对比，不混用。

## 8. 验收核对（V012）

```bash
curl -s localhost:8000/api/market/overview | jq '.kpis[] | {key,value,unit,mom_pct}'
curl -s localhost:8000/api/data/coverage | jq '.items[] | {scope,key,tracked_count,official_count,coverage_pct}'
curl -s localhost:8000/api/data/reconciliation | jq '.items[] | {check_code,status,diff_pct}'
curl -s localhost:8000/api/data/latest | jq '{total,first:.items[0]}'
```

预期：总规模 `393204.86` 亿元、基金数 `14760`、份额 `339801.32` 亿份、
非货币 `235174.25` 亿元、管理人 `165`、样本覆盖率 `4.12%`；三项对账全部 `pass`。
