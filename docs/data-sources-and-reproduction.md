# 数据来源与精确复现说明

> 当前数据集：统计截止 `2026-09-30`
> 项目：公募基金产品研究驾驶舱
> 本文只说明一件事：**如何精确复现当前页面**，以及页面上的数据来自哪里。

---

## 1. 先看结论

- **运行时不需要访问外部网站**。页面、指标、导出全部读取本地 SQLite；数据采集与页面浏览是两条独立链路。
- **精确复现依赖同一个数据库文件**：`data/processed/dashboard.db`（当前约 434 MB）。
- 该数据库被 `.gitignore` 排除，**仅 `git clone` 不会带上**；项目包必须额外包含这个文件。
- 只要「同一份代码 + 同一个 `dashboard.db`」，启动后即为当前页面，不需要重新采集。
- 市场级数据来自 AMAC 官方月报；产品级来自东方财富公开接口的代表性样本；两者口径不同，页面分别标注。

---

## 2. 当前数据集与数据来源

### 2.1 数据集概况

| 项目 | 当前值 |
| --- | --- |
| 统计截止 | 2026-09-30 |
| 数据类型 | 真实数据 |
| 市场级来源 | AMAC 官方月报 |
| 产品级来源 | 东方财富公开接口代表性样本 |
| 样本规模 | 1,200 只主产品 / 2,338 个份额 |
| 样本覆盖率 | 16,211.04 亿元，占官方全市场 4.12% |

当前数据主要行数：

| 表 | 行数 |
| --- | ---: |
| `fact_fund_nav` | 2,533,238 |
| `fact_fund_monthly` | 26,444 |
| `fact_fund_latest` | 25,328 |
| `fact_issue_market` | 7,313 |
| `dim_fund` | 1,200 |
| `dim_share_class` | 2,338 |

### 2.2 市场级：AMAC 官方月报

| 项目 | 说明 |
| --- | --- |
| 来源 | 中国证券投资基金业协会 · 公募基金市场数据 |
| 入口 | <https://www.amac.org.cn/sjtj/tjbg/gmjj/> |
| 最新一期 | 2026 年 9 月月报，`.../202610/P020261028612999638714.pdf` |
| 采集范围 | 2020-02 至 2026-09，共 80 期 |
| 解析器 | `backend/app/pipeline/live/amac.py`（`amac-pdf-2`） |
| 可提供 | 全市场基金数量、份额、规模、六分类结构、管理人数量、官方合计 |
| 不可提供 | 单只产品净值、季度规模/申赎、基金经理明细 |

口径说明：

- 2025-11 起按月报六分类披露：股票 / 混合 / 债券 / 货币 / FOF / 其他；
- 2025-10 及更早按封闭式/开放式披露，存入 `fact_market_legacy_monthly`，**不与六分类相加**；
- 官方合计单独存 `fact_market_total_monthly`；
- 每期 PDF 的 URL、发布时间、SHA256、解析器版本保存在 `source_snapshot`。

### 2.3 产品级：东方财富 · 天天基金公开接口

| 用途 | 端点/页面 | 标准表 |
| --- | --- | --- |
| 基金名录 | `fund.eastmoney.com/js/fundcode_search.js` | `dim_fund` 基础信息 |
| 全量最新净值 | 天天基金公开净值页 | `fact_fund_latest` |
| 单只历史净值 | `fund.eastmoney.com/pingzhongdata/{code}.js` | `fact_fund_nav` |
| 季度规模/份额/申赎 | `fundf10.eastmoney.com/FundArchivesDatas.aspx?type=gmbd&mode=0&code=` | `fact_fund_monthly` |
| 费率 | 基金档案页 | `dim_share_class` |
| 新发列表 | 新发基金页 | `fact_issue` / `fact_issue_market` |
| 经理映射 | 基金经理页 | `dim_manager`、`dim_fund.manager_person` |
| 公司规模 | 基金公司页 | 仅参考，不替代 AMAC 管理人数量 |

当前样本口径：

- A/C 份额按「基金公司 + 归一化基础简称」归并主产品，不重复计数；
- 六个一级分类均有覆盖；
- 规模为季度期末值，不是实时规模；
- 全市场新发是独立公开列表：7,313 行份额级披露，按主产品去重后 3,768 只；
- 样本加总不等于全市场，产品/管理人结论只代表样本范围。

产品级数据仅用于研究演示；正式生产应替换为持牌数据商（Wind / Choice / iFinD / 聚源）。

### 2.4 不参与运行的来源

- **AKShare**：仅做过只读探针，不进入运行时，也不提供数据授权。
- **证监会 EID**：仅做过名录/公告 POC，不是当前产品级主数据源。
- **`data/raw/real_probe/`**：真实源只读探针产物，不参与运行时。
- **`data/raw/*.csv`**：固定种子样例，用于历史回归；不属于当前页面。

---

## 3. 精确复现需要哪些文件

```
jijin/
  backend/                       # 后端代码（必须一致）
  frontend/                      # 前端代码（必须一致）
  docs/
  data/
    processed/
      dashboard.db               # 必须：当前数据集数据库（约 434 MB）
    raw/
      live/                      # 可选：采集缓存，仅重新采集/预览时需要
```

说明：

- **只浏览当前页面**：只需要 `dashboard.db`，不需要 `data/raw/live/`。
- **`data/raw/live/` 约 192 MB**：含 AMAC PDF/JSON、东方财富 bulk/deep 缓存；保留它可用于离线重建或差异预览，但不是启动页面的必要条件。
- **`data/raw/*.csv`**：样例链路数据，与当前页面无关；不影响精确复现，但不要用它覆盖数据库。

---

## 4. 精确复现步骤

### 4.1 环境要求

当前验证环境：

| 组件 | 版本 |
| --- | --- |
| Python | 3.12.9 |
| Node.js | 24.18.0 |
| npm | 11.16.0 |

建议 Python 3.11+、Node.js 20+。真实数据已经包含在数据库中，**复现过程不需要联网采集**。

### 4.2 放置当前数据集数据库

```bash
cd jijin
mkdir -p data/processed
cp /path/to/dashboard.db data/processed/dashboard.db
```

注意：

- 如果项目里已有旧的 `dashboard.db`，先备份再替换；
- 不要在数据库缺失时启动后端，否则后端会自动生成样例数据，而不是当前页面；
- 若使用自定义路径，可设置：

```bash
export FUND_DASH_DB=/absolute/path/to/dashboard.db
```

### 4.3 安装依赖

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt

cd frontend
npm install
cd ..
```

### 4.4 启动

```bash
./start.sh
```

启动逻辑：

1. 后端打开 `data/processed/dashboard.db`；
2. 检测到已存在的当前数据，直接加载；
3. **不会自动生成样例数据，也不会覆盖现有数据**；
4. 前端通过 Vite 代理访问后端。

访问地址：

- 前端：<http://127.0.0.1:5173>
- 后端：<http://127.0.0.1:8000>
- API 文档：<http://127.0.0.1:8000/docs>

如果 5173 被占用，Vite 会提示实际端口，以终端输出为准。

停止：在 `start.sh` 终端按 `Ctrl+C`。

### 4.5 分别启动（可选）

```bash
# 后端
cd backend
../.venv/bin/python -m uvicorn app.main:app --port 8000

# 前端，另开终端
cd frontend
npm run dev
```

### 4.6 不要执行采集

精确复现当前页面时，**不要运行**：

```bash
backend/scripts/live_update.py
```

它会重新联网采集并原子替换当前数据，结果取决于采集当日的数据源，不能保证仍与当前页面一致。数据中心页面的「采集并更新数据」同理。

---

## 5. 复现验证

### 5.1 健康检查

```bash
curl -s http://127.0.0.1:8000/api/health
```

预期：

```json
{
  "status": "ok",
  "stat_period": "2026-09-30"
}
```

### 5.2 接口冒烟测试

后端运行中执行：

```bash
.venv/bin/python backend/scripts/smoke_test.py
```

当前预期：**通过 40 / 失败 0**。

### 5.3 前端类型检查与构建

```bash
cd frontend
npx tsc --noEmit
npm run build
```

### 5.4 当前数据关键数值

| 指标 | 预期值 |
| --- | ---: |
| AMAC 官方基金数 | 14,760 只 |
| AMAC 官方规模 | 393,204.86 亿元 |
| AMAC 管理人 | 165 家 |
| 产品样本主产品 | 1,200 只 |
| 产品样本份额 | 2,338 个 |
| 样本规模覆盖率 | 4.12% |
| 最新净值快照 | 25,328 行 |
| 全市场新发披露 | 7,313 行 / 3,768 只主产品 |

### 5.5 数据新鲜度

```bash
curl -s http://127.0.0.1:8000/api/data/freshness
```

当前为 `overall=warn`：通过 6 项、关注 2 项、异常 0 项。关注项是样本覆盖率 4.12% 和质量警告 2 条，不是运行故障。

---

## 6. 口径与限制

1. **市场级 ≠ 产品级**：AMAC 是官方行业总量；东方财富是产品样本，样本加总不等于全市场。
2. **基金数量按主产品**：A/C 份额合并计数，份额类别数单独展示。
3. **规模是期末值**：不是实时规模；规模增量不等于资金净流入。
4. **资金流是估算**：季度 `(申购份额 − 赎回份额) × 期末单位净值`。
5. **业绩统一口径**：复权累计净值、同一区间、同一截止日；不足数据为空值，不补 0。
6. **同类分组**：按二级分类，跨分类不排名。
7. **QDII/港股通**：区域标签，不作为可加总的一级分类。
8. **全市场新发不是 AMAC 官方统计**：来源东方财富公开列表，A/C 合并，公开列表无稳定主键，因此不做详情下钻。
9. **SQLite 适合演示**：全量复制与频繁重写不可持续；生产应改为增量/分析型数据库。
10. **不构成投资建议**：系统不提供交易、申购、赎回能力。

更多口径决策：

- [`docs/caliber-decisions.md`](caliber-decisions.md)（D1–D18）
- [`docs/metric-spec.md`](metric-spec.md)
- [`docs/real-data-pipeline.md`](real-data-pipeline.md)
- [`docs/data-dictionary.md`](data-dictionary.md)

---

## 7. 常见问题

**Q：启动后页面显示「样例数据」，不是当前数据？**
A：说明后端没有读到正确的 `dashboard.db`。停止服务，检查 `data/processed/dashboard.db` 是否存在且为提供方给的文件，或检查 `FUND_DASH_DB` 是否指向了其他数据库。

**Q：只有代码、没有数据库，能否启动？**
A：可以启动，但只会生成样例数据，无法精确复现当前页面。请向项目提供方获取 `dashboard.db`。

**Q：需要联网吗？**
A：浏览、导出、冒烟测试都不需要联网。只有重新采集数据时才需要访问 AMAC 与东方财富。

**Q：端口被占用？**
A：后端 8000 被占用时改用 `--port 8001`，并同步修改 `frontend/vite.config.ts` 的代理地址；前端 5173 被占用时以 Vite 输出的实际端口为准。

**Q：更新会保留旧数据吗？**
A：不会。更新会原子替换当前数据集，系统不保留历史批次、也不提供版本切换。若需要保留某次数据，请在更新前备份 `dashboard.db`。
