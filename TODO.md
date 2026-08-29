# Panfeng TODO

## Market-dependent checks

- [ ] On the next trading day after 09:30 Asia/Shanghai, run the intraday heartbeat and require valid Tencent + Eastmoney evidence for any candidate.
- [ ] After that session closes, run `scripts/panfeng-heartbeat.sh --session close --refresh all --format text` and verify the target trade date, source gates, `final_actions[*].executable`, and T+1 fields.
- [ ] After the one-trading-day evaluation window ends, rerun `tools/review_signals.py` with the actual review date and settle the current `pending` review.
- [ ] Keep the fail-closed gate if either source is missing, timestamps are outside a trading session, dates disagree, or an ETF falls behind the target date.

## Next product target

- [ ] Prepare and approve a Phase 8 read-only dashboard specification before adding UI or dependencies.
- [ ] Reuse `report.json` as the only action fact source; expose provenance, gate status, blocked reasons, and review state without any order or broker path.

## Current evidence

- Latest close heartbeat is blocked only by optional intraday probe evidence; no action is executable.
- Daily and static verification are complete; do not treat the pending review as a final performance result.
