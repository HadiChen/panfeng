-- 2026-12-25: 两层风险预算（单笔 = 权益 × 1%，总在场风险帽 = 权益 × 3%）
-- 与峰值权益（回撤熔断基准）。
--
-- 旧语义下 risk_budget 同时充当单笔上限与总帽；这里按当前权益重定口径：
--   * peak_equity 以当前 total_equity（负值按 0）起算，不制造虚假回撤；
--   * risk_budget 改为单笔风险预算（equity × 1%）；
--   * total_risk_budget 为总在场风险帽（equity × 3%）。
-- 余额为 0 或负的账户按 0 计，SQL 侧 ROUND 到列精度（6 位小数）。
ALTER TABLE holding_accounts
    ADD COLUMN IF NOT EXISTS peak_equity DECIMAL(18, 6);
ALTER TABLE holding_accounts
    ADD COLUMN IF NOT EXISTS total_risk_budget DECIMAL(18, 6);

-- 只回填旧库：total_risk_budget IS NULL 即尚未按新口径重定过。
-- 重复执行不得按当前 total_equity 覆盖已结算的 risk_budget。
UPDATE holding_accounts
   SET risk_budget = ROUND(GREATEST(total_equity, 0) * 0.01, 6)
 WHERE risk_budget IS NOT NULL AND total_risk_budget IS NULL;

UPDATE holding_accounts
   SET total_risk_budget = ROUND(GREATEST(total_equity, 0) * 0.03, 6)
 WHERE total_risk_budget IS NULL;

UPDATE holding_accounts
   SET peak_equity = GREATEST(total_equity, 0)
 WHERE peak_equity IS NULL;
