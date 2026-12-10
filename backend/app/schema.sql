-- 公募基金研究驾驶舱 · SQLite 物理模型
-- 所有事实表均带 version_id，实现"数据版本 -> 看板"的可回溯切换。

CREATE TABLE IF NOT EXISTS dataset_version (
    version_id      TEXT PRIMARY KEY,
    version_no      INTEGER NOT NULL,
    label           TEXT,
    stat_period     TEXT,          -- 数据统计截止期末（如 2026-09）
    created_at      TEXT NOT NULL, -- 数据加工完成时间
    raw_hash        TEXT,          -- 原始输入指纹，用于判断是否需要重建
    status          TEXT NOT NULL, -- active / archived / preview
    source_summary  TEXT,          -- JSON
    quality_json    TEXT,          -- JSON 摘要
    is_sample       INTEGER DEFAULT 1,
    profile_json    TEXT,          -- JSON：数据集画像（期间/样本量/覆盖率）
    notes           TEXT
);

CREATE TABLE IF NOT EXISTS ingest_run (
    run_id          TEXT PRIMARY KEY,
    version_id      TEXT,
    mode            TEXT NOT NULL, -- full / incremental / file_import
    trigger         TEXT NOT NULL, -- manual / api
    started_at      TEXT NOT NULL,
    finished_at     TEXT,
    status          TEXT NOT NULL, -- queued / running / success / failed / preview_ready
    stage           TEXT,
    progress        INTEGER DEFAULT 0,
    log             TEXT,
    stats_json      TEXT,
    quality_json    TEXT,
    preview_json    TEXT
);

CREATE TABLE IF NOT EXISTS dim_category (
    version_id      TEXT NOT NULL,
    category_code   TEXT NOT NULL,
    category_name   TEXT NOT NULL,
    level           INTEGER NOT NULL,
    parent_code     TEXT,
    is_money_market INTEGER DEFAULT 0,
    PRIMARY KEY (version_id, category_code)
);

CREATE TABLE IF NOT EXISTS dim_manager (
    version_id      TEXT NOT NULL,
    manager_id      TEXT NOT NULL,
    manager_name    TEXT NOT NULL,
    short_name      TEXT,
    established_date TEXT,
    PRIMARY KEY (version_id, manager_id)
);

-- 官方行业统计口径（市场级，权威总规模）
CREATE TABLE IF NOT EXISTS fact_market_monthly (
    version_id      TEXT NOT NULL,
    stat_date       TEXT NOT NULL,   -- YYYY-MM-DD（期末）
    category_code   TEXT NOT NULL,
    fund_count      INTEGER,
    share_count     INTEGER,
    aum_yi          REAL,            -- 亿元
    shares_yi       REAL,            -- 亿份
    source          TEXT,
    format          TEXT DEFAULT 'six_category', -- six_category / closed_open
    is_subtotal     INTEGER DEFAULT 0,           -- QDII/全部/开放式等，不参与加总
    source_url      TEXT,
    published_at    TEXT,
    PRIMARY KEY (version_id, stat_date, category_code)
);

CREATE TABLE IF NOT EXISTS fact_market_total_monthly (
    version_id      TEXT NOT NULL,
    stat_date       TEXT NOT NULL,
    fund_count      INTEGER,
    share_count     INTEGER,
    aum_yi          REAL,
    shares_yi       REAL,
    manager_count   INTEGER,
    non_money_aum_yi REAL,
    mom_aum_pct     REAL,
    yoy_aum_pct     REAL,
    format          TEXT DEFAULT 'six_category',
    source_url      TEXT,
    published_at    TEXT,
    PRIMARY KEY (version_id, stat_date)
);

CREATE TABLE IF NOT EXISTS dim_fund (
    version_id      TEXT NOT NULL,
    fund_id         TEXT NOT NULL,
    fund_code       TEXT,
    fund_name       TEXT NOT NULL,
    category_code   TEXT NOT NULL,
    sub_category    TEXT,
    manager_id      TEXT NOT NULL,
    manager_name    TEXT NOT NULL,
    inception_date  TEXT,
    is_index        INTEGER DEFAULT 0,
    region          TEXT DEFAULT '境内',   -- 境内 / QDII / 港股通（标签，不与分类加总）
    is_money_market INTEGER DEFAULT 0,
    status          TEXT DEFAULT '存续',
    full_name       TEXT,
    manager_person  TEXT,
    PRIMARY KEY (version_id, fund_id)
);

CREATE TABLE IF NOT EXISTS dim_share_class (
    version_id      TEXT NOT NULL,
    share_id        TEXT NOT NULL,
    fund_id         TEXT NOT NULL,
    share_code      TEXT NOT NULL,
    share_name      TEXT,
    share_class     TEXT,            -- A / C / E / I ...
    mgmt_fee        REAL,            -- 年管理费率（%）
    custody_fee     REAL,
    sales_service_fee REAL,
    subscription_fee REAL,
    redemption_fee  REAL,
    currency        TEXT DEFAULT 'CNY',
    is_backend      INTEGER DEFAULT 0,
    PRIMARY KEY (version_id, share_id)
);

CREATE TABLE IF NOT EXISTS fact_fund_monthly (
    version_id      TEXT NOT NULL,
    stat_date       TEXT NOT NULL,
    share_id        TEXT NOT NULL,
    fund_id         TEXT NOT NULL,
    aum_yi          REAL,
    shares_yi       REAL,
    nav             REAL,
    nav_accum       REAL,
    net_inflow_yi   REAL,            -- 估算净申购 = 净申购份额 × 期间日均净值
    period_type     TEXT DEFAULT 'month', -- month / quarter
    subscribe_yi    REAL,            -- 期间申购（亿份，季度披露）
    redeem_yi       REAL,            -- 期间赎回（亿份）
    flow_method     TEXT,            -- 估算方法说明
    PRIMARY KEY (version_id, stat_date, share_id)
);

CREATE TABLE IF NOT EXISTS fact_fund_nav (
    version_id      TEXT NOT NULL,
    share_id        TEXT NOT NULL,
    nav_date        TEXT NOT NULL,
    nav_accum       REAL NOT NULL,   -- 复权累计净值/指数
    nav_unit        REAL,            -- 单位净值
    source          TEXT,
    PRIMARY KEY (version_id, share_id, nav_date)
);

CREATE TABLE IF NOT EXISTS fact_fund_latest (
    version_id      TEXT NOT NULL,
    stat_date       TEXT NOT NULL,
    share_id        TEXT NOT NULL,
    share_code      TEXT NOT NULL,
    fund_id         TEXT,
    fund_name       TEXT,
    category_code   TEXT,
    nav             REAL,
    nav_accum       REAL,
    daily_return    REAL,
    purchase_status TEXT,
    redemption_status TEXT,
    fee_pct         REAL,
    source          TEXT,
    PRIMARY KEY (version_id, stat_date, share_code)
);

CREATE TABLE IF NOT EXISTS fact_market_legacy_monthly (
    version_id      TEXT NOT NULL,
    stat_date       TEXT NOT NULL,
    segment_code    TEXT NOT NULL,   -- CLOSED / OPEN / OPEN_EQUITY ...
    fund_count      INTEGER,
    shares_yi       REAL,
    aum_yi          REAL,
    source          TEXT,
    PRIMARY KEY (version_id, stat_date, segment_code)
);

CREATE TABLE IF NOT EXISTS source_snapshot (
    version_id      TEXT,
    snapshot_id     TEXT PRIMARY KEY,  -- source:url_hash:fetched_at
    source_id       TEXT NOT NULL,
    url             TEXT,
    fetched_at      TEXT NOT NULL,
    published_at    TEXT,
    http_status     INTEGER,
    content_sha256  TEXT,
    parser_version  TEXT,
    storage_path    TEXT,
    rows            INTEGER,
    note            TEXT
);

CREATE TABLE IF NOT EXISTS coverage_stat (
    version_id      TEXT NOT NULL,
    stat_date       TEXT NOT NULL,
    scope           TEXT NOT NULL,   -- category / manager / total
    key             TEXT NOT NULL,
    tracked_count   INTEGER,
    official_count  INTEGER,
    tracked_aum_yi  REAL,
    official_aum_yi REAL,
    coverage_pct    REAL,
    PRIMARY KEY (version_id, stat_date, scope, key)
);

CREATE TABLE IF NOT EXISTS reconciliation_result (
    version_id      TEXT NOT NULL,
    check_code      TEXT NOT NULL,
    status          TEXT NOT NULL,   -- pass / warn / fail
    expected        REAL,
    actual          REAL,
    diff_pct        REAL,
    message         TEXT,
    PRIMARY KEY (version_id, check_code)
);

CREATE TABLE IF NOT EXISTS fact_issue (
    version_id      TEXT NOT NULL,
    issue_id        TEXT NOT NULL,
    fund_id         TEXT NOT NULL,
    share_code      TEXT,
    manager_id      TEXT,
    category_code   TEXT,
    issue_start     TEXT,            -- 募集开始
    issue_end       TEXT,            -- 募集结束
    establish_date  TEXT,            -- 成立日（缺失表示尚未成立）
    raised_amount_yi REAL,
    status          TEXT,            -- 发行中 / 已成立 / 募集失败
    PRIMARY KEY (version_id, issue_id)
);

CREATE TABLE IF NOT EXISTS fact_issue_market (
    version_id      TEXT NOT NULL,
    issue_id        TEXT NOT NULL,
    fund_code       TEXT,
    fund_name       TEXT,
    group_key       TEXT,
    manager_name    TEXT,
    manager_person  TEXT,
    category_code   TEXT,
    category_text   TEXT,
    issue_start     TEXT,
    issue_end       TEXT,
    establish_date  TEXT,
    raised_amount_yi REAL,
    status          TEXT,
    source          TEXT,
    source_url      TEXT,
    PRIMARY KEY (version_id, issue_id)
);

CREATE TABLE IF NOT EXISTS fact_fund_perf (
    version_id      TEXT NOT NULL,
    fund_id         TEXT NOT NULL,
    share_id        TEXT NOT NULL,
    stat_date       TEXT NOT NULL,
    ret_1m          REAL,
    ret_3m          REAL,
    ret_6m          REAL,
    ret_1y          REAL,
    ret_ytd         REAL,
    ret_since_inception REAL,
    ann_vol_1y      REAL,
    max_drawdown_1y REAL,
    peer_group      TEXT,
    peer_rank       INTEGER,
    peer_count      INTEGER,
    peer_percentile REAL,
    PRIMARY KEY (version_id, stat_date, share_id)
);

CREATE TABLE IF NOT EXISTS fact_manager_rank (
    version_id      TEXT NOT NULL,
    stat_date       TEXT NOT NULL,
    manager_id      TEXT NOT NULL,
    aum_yi          REAL,
    non_money_aum_yi REAL,
    fund_count      INTEGER,
    share_count     INTEGER,
    rank            INTEGER,
    prev_rank       INTEGER,
    rank_change     INTEGER,
    market_share_pct REAL,
    PRIMARY KEY (version_id, stat_date, manager_id)
);

CREATE TABLE IF NOT EXISTS fact_category_contribution (
    version_id      TEXT NOT NULL,
    period_type     TEXT NOT NULL,   -- mom / yoy / ytd / custom
    period_start    TEXT NOT NULL,
    period_end      TEXT NOT NULL,
    category_code   TEXT NOT NULL,
    aum_start       REAL,
    aum_end         REAL,
    delta_aum       REAL,
    contribution_pct REAL,
    growth_pct      REAL,
    PRIMARY KEY (version_id, period_type, period_end, category_code)
);

CREATE TABLE IF NOT EXISTS fact_manager_category_mix (
    version_id      TEXT NOT NULL,
    stat_date       TEXT NOT NULL,
    manager_id      TEXT NOT NULL,
    category_code   TEXT NOT NULL,
    aum_yi          REAL,
    fund_count      INTEGER,
    PRIMARY KEY (version_id, stat_date, manager_id, category_code)
);

CREATE TABLE IF NOT EXISTS data_quality_issue (
    version_id      TEXT NOT NULL,
    rule_code       TEXT NOT NULL,
    severity        TEXT NOT NULL,
    affected_rows   INTEGER,
    message         TEXT,
    sample          TEXT,
    PRIMARY KEY (version_id, rule_code)
);

CREATE TABLE IF NOT EXISTS research_note (
    note_id         TEXT PRIMARY KEY,
    title           TEXT NOT NULL,
    scenario        TEXT,
    filters_json    TEXT,
    data_version    TEXT,
    stat_period     TEXT,
    summary         TEXT,
    metrics_json    TEXT,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS data_source (
    source_id       TEXT PRIMARY KEY,
    source_name     TEXT NOT NULL,
    source_type     TEXT,            -- 官方统计 / 基金产品 / 采集工具
    layer           TEXT,
    coverage        TEXT,
    url             TEXT,
    update_freq     TEXT,
    last_success_at TEXT,
    status          TEXT,
    license_note    TEXT,
    last_attempt_at TEXT
);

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
    status          TEXT NOT NULL,      -- ok / fallback / error
    error           TEXT,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_feedback (
    generation_id   TEXT PRIMARY KEY,
    rating          INTEGER,
    comment         TEXT,
    created_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_generation_hash ON ai_generation(context_hash, created_at);
CREATE INDEX IF NOT EXISTS idx_ai_generation_scene ON ai_generation(scene, created_at);

CREATE INDEX IF NOT EXISTS idx_market_monthly ON fact_market_monthly(version_id, stat_date);
CREATE INDEX IF NOT EXISTS idx_fund_manager ON dim_fund(version_id, manager_id);
CREATE INDEX IF NOT EXISTS idx_fund_monthly ON fact_fund_monthly(version_id, stat_date);
CREATE INDEX IF NOT EXISTS idx_nav_share ON fact_fund_nav(version_id, share_id, nav_date);
CREATE INDEX IF NOT EXISTS idx_fund_latest ON fact_fund_latest(version_id, stat_date);
CREATE INDEX IF NOT EXISTS idx_legacy_market ON fact_market_legacy_monthly(version_id, stat_date);
CREATE INDEX IF NOT EXISTS idx_perf_fund ON fact_fund_perf(version_id, stat_date);
CREATE INDEX IF NOT EXISTS idx_mrank ON fact_manager_rank(version_id, stat_date, rank);
