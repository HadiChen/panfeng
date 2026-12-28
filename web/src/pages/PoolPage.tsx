import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import type { PoolEntry, PoolVersion } from "../api/models";
import { dashboardQueries } from "../api/queries";
import { displayCell, MISSING, sectorLabel } from "../display";
import { Button, Card, Empty, Tabs, Tag, Typography } from "../ui";
import { ErrorState, LoadingState, PageFrame } from "./shared";

const RESERVED_GROUPS = new Set(["indices", "etfs", "sector_indices"]);

function formatSector(code: unknown): string {
  if (typeof code !== "string" || !code.trim()) return MISSING;
  const name = sectorLabel(code);
  return name !== code ? `${name}（${code}）` : code;
}

function versionSummary(version: PoolVersion) {
  return (
    <div className="pool-version-row" key={version.version}>
      <strong>v{version.version}</strong>
      <span>{displayCell(version.as_of)}</span>
      <span>入 {(version.entries_in ?? []).length}</span>
      <span>出 {(version.entries_out ?? []).length}</span>
      <span>锁定 {(version.entries_held_locked ?? []).length}</span>
      <Typography.Text code>
        {displayCell(version.rule_snapshot)}
      </Typography.Text>
    </div>
  );
}

function diffSection(title: string, rows: Array<Record<string, unknown>>) {
  return (
    <section className="pool-diff-section" aria-label={title}>
      <Typography.Text strong>{title}</Typography.Text>
      {rows.length ? (
        <div className="pool-diff-list">
          {rows.map((row, index) => (
            <div className="pool-diff-row" key={String(row.symbol ?? index)}>
              <strong>{String(row.symbol ?? MISSING)}</strong>
              <span>{formatSector(row.sector)}</span>
              <span>{displayCell(row.reason)}</span>
            </div>
          ))}
        </div>
      ) : (
        <Empty description="无" />
      )}
    </section>
  );
}

export function PoolPage() {
  const currentQuery = useQuery(dashboardQueries.poolCurrent());
  const diffQuery = useQuery(dashboardQueries.poolDiff());
  const versionsQuery = useQuery(dashboardQueries.poolVersions());

  const groups = useMemo(() => {
    const rows = currentQuery.data?.groups ?? {};
    return Object.entries(rows).filter(
      ([group]) => !RESERVED_GROUPS.has(group),
    );
  }, [currentQuery.data]);
  const entriesBySymbol = useMemo(() => {
    const map = new Map<string, PoolEntry>();
    for (const entry of currentQuery.data?.entries ?? []) {
      map.set(entry.symbol, entry);
    }
    return map;
  }, [currentQuery.data]);

  if (currentQuery.isPending) {
    return <LoadingState label="正在读取候选池" />;
  }
  if (currentQuery.isError) {
    return (
      <ErrorState
        error={currentQuery.error}
        onRetry={() => void currentQuery.refetch()}
      />
    );
  }
  const current = currentQuery.data;
  const stockCount = groups.reduce(
    (sum, [, symbols]) => sum + symbols.length,
    0,
  );

  const items = [
    {
      key: "current",
      label: "当前池",
      children: (
        <div className="page-stack">
          <div className="paper-round-head">
            <strong>v{current?.version ?? MISSING}</strong>
            <span className="paper-round-count">
              <span>个股</span>
              <strong>{stockCount}</strong>
            </span>
            <span className="paper-round-count">
              <span>板块</span>
              <strong>{groups.length}</strong>
            </span>
            <span className="paper-round-count">
              <span>待补行业标注</span>
              <strong>{current?.unlabelled_symbols?.length ?? 0}</strong>
            </span>
            {current?.config_inconsistent && <Tag color="red">映射不一致</Tag>}
          </div>
          {groups.map(([group, symbols]) => (
            <Card
              className="terminal-card"
              key={group}
              title={formatSector(group)}
            >
              <section aria-label={`板块 ${group}`} className="pool-diff-list">
                {symbols.map((symbol) => {
                  const entry = entriesBySymbol.get(symbol);
                  return (
                    <div className="pool-diff-row" key={symbol}>
                      <strong>{symbol}</strong>
                      <span>{displayCell(entry?.added_on ?? null)}</span>
                      <span>{displayCell(entry?.reason ?? null)}</span>
                      <Typography.Text code>
                        {displayCell(entry?.rule_snapshot ?? null)}
                      </Typography.Text>
                    </div>
                  );
                })}
              </section>
            </Card>
          ))}
        </div>
      ),
    },
    {
      key: "diff",
      label: "重评 diff",
      children: diffQuery.isPending ? (
        <LoadingState label="正在读取重评结果" />
      ) : diffQuery.isError ? (
        <ErrorState
          error={diffQuery.error}
          onRetry={() => void diffQuery.refetch()}
        />
      ) : diffQuery.data?.status !== "available" ? (
        <Empty description={diffQuery.data?.reason ?? "暂无重评结果"} />
      ) : (
        <div className="page-stack">
          <div className="paper-round-head">
            <strong>{diffQuery.data.as_of}</strong>
            <Typography.Text code>{diffQuery.data.source}</Typography.Text>
          </div>
          {diffQuery.data.applied ? (
            <Typography.Text type="secondary" data-testid="pool-apply-applied">
              已应用（v{diffQuery.data.applied_version ?? MISSING}）
            </Typography.Text>
          ) : diffQuery.data.apply_command ? (
            <section className="pool-apply-command" aria-label="人工确认命令">
              <Typography.Text strong>人工确认命令</Typography.Text>
              <Typography.Text
                code
                copyable={{ text: diffQuery.data.apply_command }}
                className="pool-apply-command-text"
              >
                {diffQuery.data.apply_command}
              </Typography.Text>
            </section>
          ) : null}
          {diffSection("建议入池", diffQuery.data.entries_in ?? [])}
          {diffSection("建议淘汰", diffQuery.data.entries_out ?? [])}
          {diffSection(
            "持仓锁定保留",
            diffQuery.data.entries_held_locked ?? [],
          )}
          {diffSection("保留", diffQuery.data.entries_kept ?? [])}
        </div>
      ),
    },
    {
      key: "versions",
      label: "版本历史",
      children: versionsQuery.isPending ? (
        <LoadingState label="正在读取版本历史" />
      ) : versionsQuery.isError ? (
        <ErrorState
          error={versionsQuery.error}
          onRetry={() => void versionsQuery.refetch()}
        />
      ) : versionsQuery.data?.versions?.length ? (
        <div className="page-stack">
          {versionsQuery.data.versions.map(versionSummary)}
        </div>
      ) : (
        <Empty description="暂无换血记录" />
      ),
    },
  ];

  return (
    <PageFrame
      title="候选池"
      action={
        <div className="page-actions">
          <span className="readonly-chip">只读 · 本地</span>
          <Button
            type="tertiary"
            onClick={() => {
              void currentQuery.refetch();
              void diffQuery.refetch();
              void versionsQuery.refetch();
            }}
          >
            刷新
          </Button>
        </div>
      }
    >
      <Tabs items={items} />
    </PageFrame>
  );
}
