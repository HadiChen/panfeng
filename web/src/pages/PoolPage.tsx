import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import type { PoolEntry, PoolVersion } from "../api/models";
import { dashboardQueries } from "../api/queries";
import { SymbolCode } from "../components/SymbolCode";
import { displayCell, MISSING, sectorLabel, shortPathLabel } from "../display";
import { Button, Card, Empty, HelpTip, Tabs, Tag, Typography } from "../ui";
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
      <Tag color="blue">入 {(version.entries_in ?? []).length}</Tag>
      <Tag color="grey">出 {(version.entries_out ?? []).length}</Tag>
      <Tag color="orange">
        锁定 {(version.entries_held_locked ?? []).length}
      </Tag>
      {version.rule_snapshot ? (
        <span className="pool-snapshot-path" title={version.rule_snapshot}>
          <code>{shortPathLabel(version.rule_snapshot, 1)}</code>
        </span>
      ) : null}
    </div>
  );
}

function diffCard(
  title: string,
  rows: Array<Record<string, unknown>>,
  tone: "in" | "out" | "locked" | "kept",
) {
  return (
    <Card
      className={`terminal-card pool-diff-card--${tone}`}
      size="small"
      title={
        <div className="card-title-row">
          <span>{title}</span>
          <span className="card-count">{rows.length}</span>
        </div>
      }
    >
      <section aria-label={title}>
        {rows.length ? (
          <div className="pool-diff-list">
            {rows.map((row, index) => (
              <div className="pool-diff-row" key={String(row.symbol ?? index)}>
                <SymbolCode code={String(row.symbol ?? MISSING)} />
                <span>{formatSector(row.sector)}</span>
                <span>{displayCell(row.reason)}</span>
              </div>
            ))}
          </div>
        ) : (
          <Empty description="无" />
        )}
      </section>
    </Card>
  );
}

export function PoolPage() {
  const currentQuery = useQuery(dashboardQueries.poolCurrent());
  const diffQuery = useQuery(dashboardQueries.poolDiff());
  const versionsQuery = useQuery(dashboardQueries.poolVersions());
  const [selectedSector, setSelectedSector] = useState<string>("all");

  const groups = useMemo(() => {
    const rows = currentQuery.data?.groups ?? {};
    return Object.entries(rows).filter(
      ([group]) => !RESERVED_GROUPS.has(group),
    );
  }, [currentQuery.data]);
  const visibleGroups = useMemo(
    () =>
      selectedSector === "all"
        ? groups
        : groups.filter(([group]) => group === selectedSector),
    [groups, selectedSector],
  );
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
        <div className="tab-pane-stack">
          <section
            className="overview-kpis overview-kpis--4"
            aria-label="候选池概览"
          >
            <div className="kpi-tile kpi-tile--signal">
              <span className="kpi-label">当前版本</span>
              <strong>v{current?.version ?? MISSING}</strong>
              <span className="kpi-note">
                {current?.config_inconsistent ? (
                  <Tag color="red">映射不一致</Tag>
                ) : (
                  "配置映射正常"
                )}
              </span>
            </div>
            <div className="kpi-tile">
              <span className="kpi-label">个股</span>
              <strong>{stockCount}</strong>
              <span className="kpi-note">当前池内监控标的</span>
            </div>
            <div className="kpi-tile">
              <span className="kpi-label">板块</span>
              <strong>{groups.length}</strong>
              <span className="kpi-note">覆盖的行业分组</span>
            </div>
            <div className="kpi-tile kpi-tile--risk">
              <span className="kpi-label">
                <HelpTip
                  label="待补行业标注"
                  title="尚未绑定行业指数映射的个股数量，需人工补充映射后参与完整板块校验。"
                />
              </span>
              <strong
                className={
                  (current?.unlabelled_symbols?.length ?? 0) > 0
                    ? "is-warning"
                    : ""
                }
              >
                {current?.unlabelled_symbols?.length ?? 0}
              </strong>
              <span className="kpi-note">未归属板块的标的数</span>
            </div>
          </section>

          {groups.length > 1 ? (
            <fieldset className="compact-filter-bar" aria-label="板块筛选">
              <button
                type="button"
                className={`filter-pill${selectedSector === "all" ? " is-active" : ""}`}
                onClick={() => setSelectedSector("all")}
              >
                全部板块 ({stockCount})
              </button>
              {groups.map(([group, symbols]) => (
                <button
                  type="button"
                  key={group}
                  className={`filter-pill${selectedSector === group ? " is-active" : ""}`}
                  onClick={() => setSelectedSector(group)}
                >
                  {sectorLabel(group)} ({symbols.length})
                </button>
              ))}
            </fieldset>
          ) : null}

          <div className="pool-sector-grid">
            {visibleGroups.map(([group, symbols]) => (
              <Card
                className="terminal-card"
                size="small"
                key={group}
                title={
                  <div className="card-title-row">
                    <span>{formatSector(group)}</span>
                    <span className="card-count">{symbols.length}</span>
                  </div>
                }
              >
                <section
                  aria-label={`板块 ${group}`}
                  className="table-scroll-region"
                >
                  <table className="pool-mini-table">
                    <thead>
                      <tr>
                        <th scope="col">标的</th>
                        <th scope="col" style={{ width: 96 }}>
                          入池日
                        </th>
                        <th scope="col">入选原因</th>
                      </tr>
                    </thead>
                    <tbody>
                      {symbols.map((symbol) => {
                        const entry = entriesBySymbol.get(symbol);
                        return (
                          <tr key={symbol}>
                            <td>
                              <SymbolCode code={symbol} />
                            </td>
                            <td className="num-cell">
                              {displayCell(entry?.added_on ?? null)}
                            </td>
                            <td>
                              <div className="pool-reason-cell">
                                <span title={entry?.rule_snapshot ?? undefined}>
                                  {displayCell(entry?.reason ?? null)}
                                </span>
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </section>
              </Card>
            ))}
          </div>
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
        <div className="tab-pane-stack">
          <Card className="terminal-card" size="small">
            <div className="paper-round-head" style={{ marginBottom: 0 }}>
              <strong>{diffQuery.data.as_of}</strong>
              {diffQuery.data.source ? (
                <details
                  className="tech-meta-details tech-meta-inline"
                  title={diffQuery.data.source}
                >
                  <summary>来源文件</summary>
                  <code>{shortPathLabel(diffQuery.data.source, 2)}</code>
                </details>
              ) : null}
              {diffQuery.data.applied ? (
                <Tag color="green" data-testid="pool-apply-applied">
                  已应用（v{diffQuery.data.applied_version ?? MISSING}）
                </Tag>
              ) : null}
            </div>
          </Card>
          {!diffQuery.data.applied && diffQuery.data.apply_command ? (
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
          <div className="pool-diff-grid">
            {diffCard("建议入池", diffQuery.data.entries_in ?? [], "in")}
            {diffCard("建议淘汰", diffQuery.data.entries_out ?? [], "out")}
            {diffCard(
              "持仓锁定保留",
              diffQuery.data.entries_held_locked ?? [],
              "locked",
            )}
            {diffCard("保留", diffQuery.data.entries_kept ?? [], "kept")}
          </div>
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
        <Card className="terminal-card" size="small" title="换血版本记录">
          <div className="pool-diff-list">
            {versionsQuery.data.versions.map(versionSummary)}
          </div>
        </Card>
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
