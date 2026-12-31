-- 026: ML 影子账本（研究探针 / 风控过滤器观察模式，前向只增）。
--
-- 每个 close 交易日由 heartbeat 的 `ml_observation` 辅助层写入（不新增定时任务）：
--   * 当日 v2 策略候选（含是否可执行、被什么原因拦下）；
--   * 冻结观察模型对该标的的当日打分（概率 / 当日横截面排名 / 分位）；
--   * T+1/3/5/10 前向收益，由后续 close 轮逐日回填。收益口径同
--     `panfeng.ml.features.make_labels`：按标的自身日线前移 N 根收盘价，
--     close-to-close 原始收益，**非净收益**，不回填成本。
--
-- 这张表永不进入决策链：v2 决策不读、不写、不依赖它。它只作为研究观察与
-- 未来元标签（风控过滤器）的样本账本。`model_*` 为 NULL 表示当日无法打分
-- （缺日线或横截面过薄），不猜、不补。模型版本由快照哈希确定，换模型后
-- 旧行保留原版本，新行写新版本。

CREATE TABLE IF NOT EXISTS ml_shadow_ledger (
    trade_date DATE NOT NULL,
    candidate_id VARCHAR NOT NULL,
    symbol VARCHAR NOT NULL,
    strategy_id VARCHAR,
    setup_type VARCHAR,
    classification VARCHAR,
    action_type VARCHAR,
    executable BOOLEAN,
    blocked_reason_codes VARCHAR,
    market_regime VARCHAR,
    model_version VARCHAR NOT NULL,
    model_probability DOUBLE,
    model_rank INTEGER,
    model_percentile DOUBLE,
    model_risk DOUBLE,
    forward_return_1d DOUBLE,
    forward_return_3d DOUBLE,
    forward_return_5d DOUBLE,
    forward_return_10d DOUBLE,
    outcome_updated_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL,
    PRIMARY KEY (trade_date, candidate_id)
);

CREATE INDEX IF NOT EXISTS idx_ml_shadow_ledger_symbol
    ON ml_shadow_ledger (symbol, trade_date);
